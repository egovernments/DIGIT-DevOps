import datetime
import json
import logging
import re
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler
from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler

import audit
import azure_ops
import config
import store

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("scaler-bot")

_IST = ZoneInfo(config.TZ)
_scheduler = BackgroundScheduler(timezone="UTC")
_app = None  # set in main()


# ---------- helpers ----------

def now_utc():
    return datetime.datetime.now(datetime.timezone.utc)


def parse_duration(text):
    m = re.fullmatch(r"(?:(\d+)d)?(?:(\d+)h)?(?:(\d+)m)?", text.strip().lower())
    if not m or not any(m.groups()):
        return None
    days, hours, mins = (int(x) if x else 0 for x in m.groups())
    delta = datetime.timedelta(days=days, hours=hours, minutes=mins)
    return delta or None


def fmt(dt):
    if dt is None:
        return "unknown"
    if isinstance(dt, str):
        dt = datetime.datetime.fromisoformat(dt)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    return dt.astimezone(_IST).strftime("%d %b %Y, %H:%M IST")


def allowed(user_id):
    return not config.ALLOWLIST or user_id in config.ALLOWLIST


def post_channel(text):
    try:
        _app.client.chat_postMessage(channel=config.ALERT_CHANNEL, text=text)
    except Exception as exc:  # noqa: BLE001
        log.error("channel post failed: %s", exc)


HELP = (
    "*Usage*\n"
    "• `/scale pause <cluster> <duration> [reason]` — hold scale-down (e.g. `3d`, `12h`, `2d6h`)\n"
    "• `/scale resume <cluster>` — resume scale-down now\n"
    "• `/scale status` — active pauses\n"
    "• `/scale list` — clusters and next scale-down"
)


# ---------- block builders ----------

def confirm_blocks(action, cluster, minutes, reason):
    sd = azure_ops.get_scale_down(cluster)
    if action == "pause":
        resume_at = now_utc() + datetime.timedelta(minutes=minutes)
        lines = [
            f"*Pause scale-down on* `{cluster}`?",
            f"Next scale-down now: *{fmt(sd['next_run'])}*",
            f"Resumes automatically: *{fmt(resume_at)}*",
            f"Reason: {reason}",
        ]
    else:
        lines = [
            f"*Resume scale-down on* `{cluster}` now?",
            f"Currently enabled: *{sd['is_enabled']}*",
        ]
    value = json.dumps({"action": action, "cluster": cluster, "minutes": minutes, "reason": reason})
    return [
        {"type": "section", "text": {"type": "mrkdwn", "text": "\n".join(lines)}},
        {
            "type": "actions",
            "elements": [
                {
                    "type": "button",
                    "style": "primary",
                    "text": {"type": "plain_text", "text": "Confirm"},
                    "action_id": "scale_confirm",
                    "value": value,
                },
                {
                    "type": "button",
                    "text": {"type": "plain_text", "text": "Cancel"},
                    "action_id": "scale_cancel",
                    "value": "cancel",
                },
            ],
        },
    ]


def status_blocks():
    pauses = store.list_pauses()
    if not pauses:
        return [{"type": "section", "text": {"type": "mrkdwn", "text": "No active pauses."}}]
    rows = ["*Active pauses*"]
    for cluster, p in pauses.items():
        rows.append(
            f"• `{cluster}` — resumes *{fmt(p['resume_at'])}* "
            f"(by <@{p['user']}>, {p.get('reason') or 'no reason'})"
        )
    return [{"type": "section", "text": {"type": "mrkdwn", "text": "\n".join(rows)}}]


def list_blocks():
    rows = ["*Clusters*"]
    for name in azure_ops.CLUSTERS:
        try:
            sd = azure_ops.get_scale_down(name)
            state = "enabled" if sd["is_enabled"] else "*PAUSED*"
            rows.append(f"• `{name}` — scale-down {state}, next {fmt(sd['next_run'])}")
        except Exception as exc:  # noqa: BLE001
            rows.append(f"• `{name}` — error reading schedule: {exc}")
    return [{"type": "section", "text": {"type": "mrkdwn", "text": "\n".join(rows)}}]


# ---------- actions ----------

def do_pause(cluster, minutes, reason, user, respond):
    resume_at = now_utc() + datetime.timedelta(minutes=minutes)
    try:
        azure_ops.set_scale_down(cluster, False)
    except Exception as exc:  # noqa: BLE001
        respond(replace_original=True, text=f":x: Failed to pause `{cluster}`: {exc}")
        return
    store.add_pause(cluster, resume_at, user, reason)
    _schedule_resume(cluster, resume_at)
    audit.record("pause", cluster, user, {"resume_at": resume_at.isoformat(), "reason": reason})
    respond(
        replace_original=True,
        text=f":white_check_mark: Paused scale-down on `{cluster}` until {fmt(resume_at)}. "
        f"It resumes automatically.",
    )
    post_channel(f":pause_button: <@{user}> paused scale-down on *{cluster}* "
                 f"until {fmt(resume_at)} ({reason}).")


def do_resume(cluster, user, respond):
    try:
        azure_ops.set_scale_down(cluster, True)
    except Exception as exc:  # noqa: BLE001
        respond(replace_original=True, text=f":x: Failed to resume `{cluster}`: {exc}")
        return
    store.remove_pause(cluster)
    _cancel_resume(cluster)
    audit.record("resume", cluster, user, {})
    respond(replace_original=True, text=f":white_check_mark: Resumed scale-down on `{cluster}`.")
    post_channel(f":arrow_forward: <@{user}> resumed scale-down on *{cluster}*.")


def auto_resume(cluster):
    try:
        azure_ops.set_scale_down(cluster, True)
        store.remove_pause(cluster)
        audit.record("auto_resume", cluster, "system", {})
        post_channel(f":alarm_clock: Auto-resumed scale-down on *{cluster}* (pause expired).")
    except Exception as exc:  # noqa: BLE001
        post_channel(f":x: Auto-resume FAILED for *{cluster}*: {exc}. Please check manually.")


# ---------- scheduler wiring ----------

def _schedule_resume(cluster, resume_at):
    _scheduler.add_job(
        auto_resume, "date", run_date=resume_at, args=[cluster],
        id=f"resume:{cluster}", replace_existing=True,
    )


def _cancel_resume(cluster):
    try:
        _scheduler.remove_job(f"resume:{cluster}")
    except Exception:  # noqa: BLE001
        pass


def reload_pending():
    for cluster, p in store.list_pauses().items():
        resume_at = datetime.datetime.fromisoformat(p["resume_at"])
        if resume_at <= now_utc():
            auto_resume(cluster)
        else:
            _schedule_resume(cluster, resume_at)


# ---------- handlers ----------

def handle_scale(ack, respond, command):
    ack()
    _route((command.get("text") or "").strip().split(), command, respond)


def _sub_command(sub):
    # Handler for the per-function commands (/scale-pause, /scale-resume, ...).
    def handler(ack, respond, command):
        ack()
        _route([sub] + (command.get("text") or "").strip().split(), command, respond)
    return handler


def _route(parts, command, respond):
    if not parts:
        respond(HELP)
        return
    sub = parts[0].lower()
    if sub == "status":
        respond(blocks=status_blocks())
        return
    if sub == "list":
        respond(blocks=list_blocks())
        return
    if sub not in ("pause", "resume"):
        respond(HELP)
        return
    if len(parts) < 2:
        respond(f"Usage: `/scale {sub} <cluster> ...`")
        return
    cluster = parts[1]
    if cluster not in azure_ops.CLUSTERS:
        respond(f"Unknown cluster `{cluster}`. Try `/scale list`.")
        return
    if not allowed(command["user_id"]):
        respond(":lock: You are not on the allow-list for scale actions.")
        return
    if sub == "resume":
        respond(blocks=confirm_blocks("resume", cluster, 0, None))
        return
    if len(parts) < 3:
        respond("Usage: `/scale pause <cluster> <duration like 3d> [reason]`")
        return
    delta = parse_duration(parts[2])
    if delta is None:
        respond(f"Bad duration `{parts[2]}`. Examples: `3d`, `12h`, `2d6h`.")
        return
    if delta > datetime.timedelta(days=config.MAX_PAUSE_DAYS):
        respond(f"Max pause is {config.MAX_PAUSE_DAYS}d.")
        return
    reason = " ".join(parts[3:]) or "(no reason given)"
    respond(blocks=confirm_blocks("pause", cluster, int(delta.total_seconds() // 60), reason))


def on_confirm(ack, body, respond):
    ack()
    user = body["user"]["id"]
    payload = json.loads(body["actions"][0]["value"])
    if not allowed(user):
        respond(replace_original=True, text=":lock: Not on the allow-list.")
        return
    if payload["action"] == "pause":
        do_pause(payload["cluster"], payload["minutes"], payload["reason"], user, respond)
    else:
        do_resume(payload["cluster"], user, respond)


def on_cancel(ack, respond):
    ack()
    respond(replace_original=True, text="Cancelled.")


# ---------- entrypoint ----------

def main():
    global _app
    _app = App(token=config.slack_bot_token(), request_verification_enabled=False)
    _app.command("/scale")(handle_scale)
    for _name, _sub in (("/scale-pause", "pause"), ("/scale-resume", "resume"),
                        ("/scale-status", "status"), ("/scale-list", "list")):
        _app.command(_name)(_sub_command(_sub))
    _app.action("scale_confirm")(on_confirm)
    _app.action("scale_cancel")(on_cancel)
    _scheduler.start()
    reload_pending()
    log.info("%s starting (Socket Mode)", config.BOT_NAME)
    SocketModeHandler(_app, config.slack_app_token()).start()


if __name__ == "__main__":
    main()
