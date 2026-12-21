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
    return "🔴", "off", s["next_run"]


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
    ]
    if reason:
        lines.append(f"Reason: {reason}")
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
    if reason:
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
        reason = ov.get("reason")
        meta = f"_{who}_" if not reason else f"_{who} · {reason}_"
        if ov.get("type") == "reschedule":
            blocks.append(_section(
                f"🟠 *`{ov['cluster']}`* · {azure_ops.label(ov['kind'])} moved\n"
                f"→ runs *{actions.fmt_short(ov.get('when'))}*  ·  restores {actions.fmt_short(ov['reenable_at'])}\n"
                f"{meta}"
            ))
        else:
            blocks.append(_section(
                f"⏸️ *`{ov['cluster']}`* · scale-down paused\n"
                f"→ resumes *{actions.fmt_short(ov['reenable_at'])}*\n"
                f"{meta}"
            ))
    return blocks


def list_blocks():
    # One section (single line) per cluster. Slack can't tell us the client platform,
    # so we need one layout that works everywhere: a single column reads as a list on
    # desktop and stacks line-by-line on mobile. (Fields force a 2-up grid on desktop;
    # a monospace table overflows on phones -- both looked bad on one device.)
    out = [
        _header("Clusters"),
        _context("Times IST · 🟢 on · 🔴 off · ⏸️ paused · 🟠 moved"),
    ]
    for name in azure_ops.CLUSTERS:
        try:
            dg, _, dnext = _sched_state(name, "down")
            ug, _, unext = _sched_state(name, "up")
            out.append(_section(
                f"*{name}*  ·  {dg} down {actions.fmt_tbl(dnext)}  ·  {ug} up {actions.fmt_tbl(unext)}"))
        except Exception as exc:  # noqa: BLE001
            out.append(_section(f"⚠️ *{name}* — {str(exc)[:60]}"))
    return out


# ── Introspection reports (single-column, reads on desktop + mobile) ───────────

_MAX_ROWS = 20  # cap sections so we stay well under Slack's 50-block limit


def _reason_glyph(reason):
    r = (reason or "").lower()
    if "oom" in r:
        return "🟥"
    if "crash" in r or r in ("error", "failed"):
        return "🔴"
    if "image" in r or "pending" in r or "init" in r:
        return "🟡"
    return "🟠"


def overview_blocks(ov):
    ph = ov["phases"]
    phase_bits = []
    for label, glyph in (("Running", "🟢"), ("Succeeded", "✅"), ("Pending", "🟡"), ("Failed", "🔴")):
        if ph.get(label):
            phase_bits.append(f"{glyph} {ph[label]} {label}")
    blocks = [
        _header(f"Environment · {ov['cluster']}"),
        _context(f"{ov['total']} pods · {ov['nodes_ready']}/{ov['nodes_total']} nodes ready "
                 f"· {ov['namespaces']} namespaces"),
        _section("*Pods*\n" + "  ·  ".join(phase_bits)),
        _section(f"*Needs attention*\n{ov['unhealthy']} unhealthy  ·  "
                 f"{ov['running_not_ready']} running-but-not-ready"),
    ]
    if ov["problem_namespaces"]:
        lines = "\n".join(f"• `{ns}` — {n}" for ns, n in ov["problem_namespaces"])
        blocks.append(_section(f"*Top problem namespaces*\n{lines}"))
    return blocks


def unhealthy_blocks(cluster, rows, namespace=None):
    where = f"{cluster}/{namespace}" if namespace else cluster
    if not rows:
        return [_header(f"Unhealthy pods · {where}"),
                _context("Everything looks healthy ✅")]
    blocks = [_header(f"Unhealthy pods · {where}"),
              _context(f"{len(rows)} not healthy (most-restarted first)")]
    for r in rows[:_MAX_ROWS]:
        rc = f" · {r['restarts']} restarts" if r["restarts"] else ""
        blocks.append(_section(
            f"{_reason_glyph(r['reason'])} *`{r['namespace']}/{r['name']}`*\n"
            f"{r['reason']}{rc} · {r['age']}"))
    if len(rows) > _MAX_ROWS:
        blocks.append(_context(f"…and {len(rows) - _MAX_ROWS} more"))
    return blocks


def _fmt_res(res):
    if not res:
        return "—"
    return " / ".join(f"{k} {v}" for k, v in res.items())


def service_blocks(d):
    if not d.get("found"):
        return [_header(f"Service · {d['name']}"),
                _context(f"Not found in `{d['cluster']}` "
                         "(try giving the namespace, or check the name).")]
    ready = f"{d['replicas_ready']}/{d['replicas_desired']}"
    usage = (f"{d['cpu_m']}m / {d['mem_mi']}Mi" if d["metrics_available"]
             else "unavailable (pod not running)")
    lt = d["last_terminated"]
    restart_line = f"{d['restarts']}"
    if lt:
        restart_line += f" · last exit {lt['reason']}" + (
            f"({lt['exitCode']})" if lt.get("exitCode") is not None else "")
    blocks = [
        _header(f"{d['name']} · {d['namespace']} ({d['cluster']})"),
        _section(f"*Diagnosis*\n{d['diagnosis']}"),
        _section(
            f"*Replicas* {ready} ready\n"
            f"*Image* `{d['image']}`\n"
            f"*CPU / Mem (live)* {usage}\n"
            f"*Requests* {_fmt_res(d['requests'])}\n"
            f"*Limits* {_fmt_res(d['limits'])}\n"
            f"*Restarts* {restart_line}"),
    ]
    if d["warnings"]:
        warns = "\n".join(f"• {w}" for w in d["warnings"])
        blocks.append(_section(f"*Recent warnings*\n{warns}"))
    return blocks
