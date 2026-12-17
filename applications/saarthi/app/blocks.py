import datetime
import json

from app import actions, azure_ops, config, store


def _section(text):
    return {"type": "section", "text": {"type": "mrkdwn", "text": text}}


def _header(text):
    return {"type": "header", "text": {"type": "plain_text", "text": text, "emoji": True}}


def _context(text):
    return {"type": "context", "elements": [{"type": "mrkdwn", "text": text}]}


def _sched_state(name, kind):
    """(glyph, word, next_run) for a cluster's scale schedule, pause/reschedule-aware."""
    s = azure_ops.get_schedule(name, kind)
    ov = store.get(name, kind)
    if s["is_enabled"]:
        return "🟢", "on", s["next_run"]
    if ov and ov.get("type") == "pause":
        return "⏸️", "paused", s["next_run"]
    if ov and ov.get("type") == "reschedule":
        return "🟠", "moved", ov.get("when")
    return "⚪", "off", s["next_run"]


def _buttons(value):
    return {"type": "actions", "elements": [
        {"type": "button", "style": "primary", "text": {"type": "plain_text", "text": "Confirm"},
         "action_id": "saarthi_confirm", "value": value},
        {"type": "button", "text": {"type": "plain_text", "text": "Cancel"},
         "action_id": "saarthi_cancel", "value": "cancel"},
    ]}


def confirm_pause(cluster, minutes, reason):
    sd = azure_ops.get_schedule(cluster, "down")
    resume_at = actions.now_utc() + datetime.timedelta(minutes=minutes)
    lines = [
        f"*Pause scale-down on* `{cluster}`?",
        f"Next scale-down now: *{actions.fmt(sd['next_run'])}* (will be skipped)",
        f"Resumes automatically: *{actions.fmt(resume_at)}*",
        f"Reason: {reason}",
    ]
    value = json.dumps({"action": "pause", "cluster": cluster, "minutes": minutes, "reason": reason})
    return [_section("\n".join(lines)), _buttons(value)]


def confirm_resume(cluster, kind):
    s = azure_ops.get_schedule(cluster, kind)
    lines = [f"*Resume {azure_ops.label(kind)} on* `{cluster}` now?",
             f"Currently enabled: *{s['is_enabled']}*"]
    value = json.dumps({"action": "resume", "cluster": cluster, "kind": kind})
    return [_section("\n".join(lines)), _buttons(value)]


def confirm_reschedule(cluster, kind, when_iso, reason):
    when = datetime.datetime.fromisoformat(when_iso)
    s = azure_ops.get_schedule(cluster, kind)
    orig = s["next_run"]
    following = azure_ops.next_regular_occurrence(cluster, kind, orig or actions.now_utc())
    reenable = max(orig or actions.now_utc(), when) + datetime.timedelta(minutes=config.REENABLE_BUFFER_MIN)
    action = "Stop" if kind == "down" else "Start"
    lines = [
        f"*Reschedule {azure_ops.label(kind)} on* `{cluster}`?",
        f"Normally: *{actions.fmt(orig)}* (will be skipped)",
        f"New one-off: *{actions.fmt(when)}*  (runbook Action = {action})",
        f"Regular schedule resumes: *{actions.fmt(reenable)}*",
        f"Then next regular run: *{actions.fmt(following)}*",
    ]
    existing = store.get(cluster, kind)
    if existing and existing.get("type") == "pause":
        lines.append(f"_Replaces the current pause (would have resumed {actions.fmt_short(existing['reenable_at'])})_")
    elif existing and existing.get("type") == "reschedule":
        lines.append(f"_Replaces the current reschedule (to {actions.fmt_short(existing.get('when'))})_")
    lines.append(f"Reason: {reason}")
    value = json.dumps({"action": "reschedule", "cluster": cluster, "kind": kind,
                        "when": when_iso, "reason": reason})
    return [_section("\n".join(lines)), _buttons(value)]


def status_blocks():
    overrides = store.list_all()
    if not overrides:
        return [_header("Active overrides"), _context("Nothing paused or rescheduled right now.")]
    blocks = [_header("Active overrides")]
    for ov in overrides.values():
        who = f"<@{ov['user']}>" if ov.get("user") else "unknown"
        reason = ov.get("reason") or "no reason"
        if ov.get("type") == "reschedule":
            blocks.append(_section(
                f"🟠 *`{ov['cluster']}`* · {azure_ops.label(ov['kind'])} moved\n"
                f"→ runs *{actions.fmt_short(ov.get('when'))}*  ·  restores {actions.fmt_short(ov['reenable_at'])}\n"
                f"_{who} · {reason}_"
            ))
        else:
            blocks.append(_section(
                f"⏸️ *`{ov['cluster']}`* · scale-down paused\n"
                f"→ resumes *{actions.fmt_short(ov['reenable_at'])}*\n"
                f"_{who} · {reason}_"
            ))
    return blocks


def list_blocks():
    rows = []
    for name in azure_ops.CLUSTERS:
        try:
            _, dword, dnext = _sched_state(name, "down")
            _, uword, unext = _sched_state(name, "up")
            rows.append([name, dword, actions.fmt_tbl(dnext), uword, actions.fmt_tbl(unext)])
        except Exception as exc:  # noqa: BLE001
            rows.append([name, "err", str(exc)[:16], "", ""])
    cwid = max([len("CLUSTER")] + [len(r[0]) for r in rows])
    swid = max([6] + [len(r[1]) for r in rows] + [len(r[3]) for r in rows])
    twid = max([12] + [len(r[2]) for r in rows] + [len(r[4]) for r in rows])

    def line(c, ds, dt, us, ut):
        return f"{c.ljust(cwid)}   {ds.ljust(swid)} {dt.ljust(twid)}   {us.ljust(swid)} {ut}".rstrip()

    head = f"{'CLUSTER'.ljust(cwid)}   {'SCALE-DOWN'.ljust(swid + 1 + twid)}   SCALE-UP"
    table = "```\n" + head + "\n" + "\n".join(line(*r) for r in rows) + "\n```"
    return [
        _header("Clusters"),
        _context("Next run · IST · status: on · paused · moved · off"),
        _section(table),
    ]
