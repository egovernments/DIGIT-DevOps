import datetime
import json

from app import actions, azure_ops, config, store


def _section(text):
    return {"type": "section", "text": {"type": "mrkdwn", "text": text}}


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
        f"Reason: {reason}",
    ]
    value = json.dumps({"action": "reschedule", "cluster": cluster, "kind": kind,
                        "when": when_iso, "reason": reason})
    return [_section("\n".join(lines)), _buttons(value)]


def status_blocks():
    overrides = store.list_all()
    if not overrides:
        return [_section("No active pauses or reschedules.")]
    rows = ["*Active overrides*"]
    for ov in overrides.values():
        if ov.get("type") == "reschedule":
            rows.append(
                f"• `{ov['cluster']}` — {azure_ops.label(ov['kind'])} moved to "
                f"*{actions.fmt(ov.get('when'))}*, restores {actions.fmt(ov['reenable_at'])} "
                f"(by <@{ov.get('user')}>, {ov.get('reason') or 'no reason'})"
            )
        else:
            rows.append(
                f"• `{ov['cluster']}` — scale-down paused, resumes "
                f"*{actions.fmt(ov['reenable_at'])}* "
                f"(by <@{ov.get('user')}>, {ov.get('reason') or 'no reason'})"
            )
    return [_section("\n".join(rows))]


def list_blocks():
    rows = ["*Clusters* (next scale-down / scale-up, IST)"]
    for name in azure_ops.CLUSTERS:
        try:
            sd = azure_ops.get_schedule(name, "down")
            su = azure_ops.get_schedule(name, "up")
            dn = "on" if sd["is_enabled"] else "*PAUSED*"
            up = "on" if su["is_enabled"] else "*off*"
            rows.append(
                f"• `{name}` — down {dn} next {actions.fmt(sd['next_run'])} | "
                f"up {up} next {actions.fmt(su['next_run'])}"
            )
        except Exception as exc:  # noqa: BLE001
            rows.append(f"• `{name}` — error reading schedules: {exc}")
    return [_section("\n".join(rows))]
