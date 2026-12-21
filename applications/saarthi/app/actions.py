import datetime
from zoneinfo import ZoneInfo

from app import audit, azure_ops, config, scheduler, store

_IST = ZoneInfo(config.TZ)
_notify = None


def set_notifier(fn):
    global _notify
    _notify = fn


def notify(text):
    if _notify:
        _notify(text)


def now_utc():
    return datetime.datetime.now(datetime.timezone.utc)


def _reason_sfx(reason):
    return f" — {reason}" if reason else ""


def fmt(dt):
    if dt is None:
        return "unknown"
    if isinstance(dt, str):
        dt = datetime.datetime.fromisoformat(dt)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    return dt.astimezone(_IST).strftime("%d %b %Y, %H:%M IST")


def fmt_short(dt):
    if dt is None:
        return "—"
    if isinstance(dt, str):
        dt = datetime.datetime.fromisoformat(dt)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    return dt.astimezone(_IST).strftime("%a %d %b, %H:%M")


def fmt_tbl(dt):
    if dt is None:
        return "-"
    if isinstance(dt, str):
        dt = datetime.datetime.fromisoformat(dt)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    return dt.astimezone(_IST).strftime("%d %b %H:%M")


def _job_id(cluster, kind):
    return f"finish:{cluster}|{kind}"


def _arm(cluster, kind, run_at):
    scheduler.schedule_at(_job_id(cluster, kind), run_at, auto_finish, cluster, kind)


def _disarm(cluster, kind):
    scheduler.cancel(_job_id(cluster, kind))


# ---------- pause / resume ----------

def do_pause(cluster, minutes, reason, user, respond):
    resume_at = now_utc() + datetime.timedelta(minutes=minutes)
    try:
        azure_ops.set_schedule_enabled(cluster, "down", False)
    except Exception as exc:  # noqa: BLE001
        respond(replace_original=True, text=f":x: Failed to pause `{cluster}`: {exc}")
        return
    store.put({
        "cluster": cluster, "kind": "down", "type": "pause",
        "reenable_at": resume_at.isoformat(), "user": user, "reason": reason,
        "created_at": now_utc().isoformat(), "oneoff": None, "when": None,
    })
    _arm(cluster, "down", resume_at)
    audit.record("pause", cluster, user, {"resume_at": resume_at.isoformat(), "reason": reason})
    respond(replace_original=True,
            text=f":white_check_mark: Paused scale-down on `{cluster}` until {fmt(resume_at)}. "
                 f"It resumes automatically.")
    notify(f":pause_button: <@{user}> paused scale-down on *{cluster}* until {fmt(resume_at)}{_reason_sfx(reason)}.")


def do_resume(cluster, user, respond, kind="down"):
    ov = store.get(cluster, kind)
    try:
        azure_ops.set_schedule_enabled(cluster, kind, True)
        if ov and ov.get("oneoff"):
            azure_ops.cleanup_oneoffs(cluster, kind)
    except Exception as exc:  # noqa: BLE001
        respond(replace_original=True, text=f":x: Failed to resume `{cluster}`: {exc}")
        return
    store.remove(cluster, kind)
    _disarm(cluster, kind)
    audit.record("resume", cluster, user, {"kind": kind})
    respond(replace_original=True, text=f":white_check_mark: Resumed {azure_ops.label(kind)} on `{cluster}`.")
    notify(f":arrow_forward: <@{user}> resumed {azure_ops.label(kind)} on *{cluster}*.")


# ---------- reschedule (one-off time change) ----------

def do_reschedule(cluster, kind, when_utc, user, reason, respond):
    now = now_utc()
    if when_utc < now + datetime.timedelta(minutes=config.ONEOFF_MIN_LEAD_MIN):
        respond(replace_original=True,
                text=f":x: New time must be at least {config.ONEOFF_MIN_LEAD_MIN} min ahead (Azure limit).")
        return
    if when_utc > now + datetime.timedelta(days=config.MAX_RESCHEDULE_DAYS):
        respond(replace_original=True, text=f":x: Max reschedule window is {config.MAX_RESCHEDULE_DAYS}d.")
        return
    try:
        orig_next = azure_ops.get_schedule(cluster, kind)["next_run"]
        following = azure_ops.next_regular_occurrence(cluster, kind, orig_next or now)
        if following and when_utc.astimezone(_IST) >= following:
            respond(replace_original=True,
                    text=(f":x: {fmt(when_utc)} is at/after the next regular run ({fmt(following)}); "
                          f"that would skip more than one occurrence. Use `pause` for a longer hold."))
            return
        azure_ops.cleanup_oneoffs(cluster, kind)
        azure_ops.set_schedule_enabled(cluster, kind, False)
        oneoff = azure_ops.create_oneoff(cluster, kind, when_utc)
    except Exception as exc:  # noqa: BLE001
        try:
            azure_ops.set_schedule_enabled(cluster, kind, True)
        except Exception:  # noqa: BLE001
            pass
        respond(replace_original=True, text=f":x: Failed to reschedule `{cluster}` {azure_ops.label(kind)}: {exc}")
        return
    reenable_at = max(orig_next or now, when_utc) + datetime.timedelta(minutes=config.REENABLE_BUFFER_MIN)
    store.put({
        "cluster": cluster, "kind": kind, "type": "reschedule",
        "reenable_at": reenable_at.isoformat(), "user": user, "reason": reason,
        "created_at": now.isoformat(), "oneoff": oneoff, "when": when_utc.isoformat(),
    })
    _arm(cluster, kind, reenable_at)
    audit.record("reschedule", cluster, user,
                 {"kind": kind, "when": when_utc.isoformat(), "oneoff": oneoff, "reason": reason})
    respond(replace_original=True,
            text=(f":white_check_mark: Rescheduled *{azure_ops.label(kind)}* on `{cluster}` to {fmt(when_utc)}. "
                  f"Regular schedule resumes {fmt(reenable_at)}."))
    notify(f":calendar: <@{user}> moved *{azure_ops.label(kind)}* on *{cluster}* to {fmt(when_utc)}{_reason_sfx(reason)}.")


# ---------- timed restore + startup reload ----------

def auto_finish(cluster, kind):
    ov = store.get(cluster, kind)
    try:
        azure_ops.set_schedule_enabled(cluster, kind, True)
        azure_ops.cleanup_oneoffs(cluster, kind)
        store.remove(cluster, kind)
        audit.record("auto_finish", cluster, "system", {"kind": kind})
        word = "pause" if (ov and ov.get("type") == "pause") else "reschedule"
        notify(f":alarm_clock: Auto-restored *{azure_ops.label(kind)}* on *{cluster}* ({word} ended).")
    except Exception as exc:  # noqa: BLE001
        notify(f":x: Auto-restore FAILED for *{cluster}* {azure_ops.label(kind)}: {exc}. Please check manually.")


def reload_pending():
    for entry in store.list_all().values():
        cluster, kind = entry["cluster"], entry["kind"]
        run_at = datetime.datetime.fromisoformat(entry["reenable_at"])
        if run_at <= now_utc():
            auto_finish(cluster, kind)
        else:
            _arm(cluster, kind, run_at)
