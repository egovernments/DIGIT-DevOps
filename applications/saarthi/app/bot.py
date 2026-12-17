import datetime
import json
import logging

from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler

from app import actions, azure_ops, blocks, config, parser, scheduler, store

log = logging.getLogger("saarthi")
_app = None

HELP = (
    "*Saarthi* — one command, plain English.\n"
    "• `/action pause <cluster> <duration> [reason]` — hold scale-down (e.g. `2d`, `12h`, `2d6h`)\n"
    "• `/action resume <cluster>` — restore the regular schedule now\n"
    "• `/action change <cluster> scale-down to <when>` — move the next scale-down\n"
    "• `/action change <cluster> scale-up to <when>` — move the next scale-up\n"
    "• `/action status` — active pauses and reschedules\n"
    "• `/action list` — clusters, next scale-down / scale-up\n"
    "_Examples:_ `/action change unified-dev scale-down to 19 Dec 2:30 AM` · "
    "`/action scale-up unified-dev change to 19 dec 6am` · `/action pause unified-dev 2d health testing`"
)


def _allowed(uid):
    return not config.ALLOWLIST or uid in config.ALLOWLIST


def _post_channel(text):
    try:
        _app.client.chat_postMessage(channel=config.ALERT_CHANNEL, text=text)
    except Exception as exc:  # noqa: BLE001
        log.error("channel post failed: %s", exc)


def handle_action(ack, respond, command):
    ack()
    try:
        p = parser.parse(command.get("text") or "", set(azure_ops.CLUSTERS))
    except parser.ParseError as exc:
        respond(f":warning: {exc}\n\n{HELP}")
        return
    if p.intent == "help":
        respond(HELP)
        return
    if p.intent == "status":
        respond(blocks=blocks.status_blocks())
        return
    if p.intent == "list":
        respond(blocks=blocks.list_blocks())
        return
    if not _allowed(command["user_id"]):
        respond(":lock: You are not on the allow-list for scale actions.")
        return
    if p.intent == "pause":
        respond(blocks=blocks.confirm_pause(p.cluster, p.duration_min, p.reason))
    elif p.intent == "resume":
        respond(blocks=blocks.confirm_resume(p.cluster, p.kind))
    elif p.intent == "change":
        respond(blocks=blocks.confirm_reschedule(p.cluster, p.kind, p.when.isoformat(),
                                                 p.reason or "(no reason given)"))


def on_confirm(ack, body, respond):
    ack()
    user = body["user"]["id"]
    if not _allowed(user):
        respond(replace_original=True, text=":lock: Not on the allow-list.")
        return
    pl = json.loads(body["actions"][0]["value"])
    act = pl["action"]
    if act == "pause":
        actions.do_pause(pl["cluster"], pl["minutes"], pl["reason"], user, respond)
    elif act == "resume":
        actions.do_resume(pl["cluster"], user, respond, kind=pl.get("kind", "down"))
    elif act == "reschedule":
        when = datetime.datetime.fromisoformat(pl["when"])
        actions.do_reschedule(pl["cluster"], pl["kind"], when, user, pl.get("reason"), respond)


def on_cancel(ack, respond):
    ack()
    respond(replace_original=True, text="Cancelled.")


def main():
    global _app
    logging.basicConfig(level=logging.INFO)
    _app = App(token=config.slack_bot_token(), request_verification_enabled=False)
    actions.set_notifier(_post_channel)
    _app.command("/action")(handle_action)
    _app.action("saarthi_confirm")(on_confirm)
    _app.action("saarthi_cancel")(on_cancel)
    scheduler.start()
    store.migrate_legacy()
    actions.reload_pending()
    log.info("%s starting (Socket Mode)", config.BOT_NAME)
    SocketModeHandler(_app, config.slack_app_token()).start()
