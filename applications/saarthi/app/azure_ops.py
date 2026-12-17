import datetime
import functools
import uuid
from zoneinfo import ZoneInfo

import yaml
from azure.identity import DefaultAzureCredential
from azure.mgmt.automation import AutomationClient
from azure.mgmt.automation.models import (
    JobScheduleCreateParameters,
    RunbookAssociationProperty,
    ScheduleAssociationProperty,
    ScheduleCreateOrUpdateParameters,
    ScheduleUpdateParameters,
)

from app import config

_IST = ZoneInfo(config.TZ)

DOWN = "down"
UP = "up"
_SCHED_KEY = {DOWN: "scale_down_schedule", UP: "scale_up_schedule"}
_ACTION = {DOWN: "Stop", UP: "Start"}
_WORD = {DOWN: "stop", UP: "start"}
_WEEKDAY_NUM = {
    "Monday": 0, "Tuesday": 1, "Wednesday": 2, "Thursday": 3,
    "Friday": 4, "Saturday": 5, "Sunday": 6,
}


def load_clusters():
    with open(config.CLUSTERS_FILE) as f:
        return yaml.safe_load(f)["clusters"]


CLUSTERS = load_clusters()


@functools.lru_cache(maxsize=1)
def _credential():
    return DefaultAzureCredential()


@functools.lru_cache(maxsize=None)
def _client(subscription_id):
    return AutomationClient(_credential(), subscription_id)


def cluster_cfg(name):
    return CLUSTERS[name]


def _ctx(name):
    c = cluster_cfg(name)
    return _client(c["subscription_id"]), c


def schedule_name(name, kind):
    return cluster_cfg(name)[_SCHED_KEY[kind]]


def label(kind):
    return "scale-down" if kind == DOWN else "scale-up"


def get_schedule(name, kind):
    client, c = _ctx(name)
    s = client.schedule.get(c["resource_group"], c["automation_account"], schedule_name(name, kind))
    week_days = None
    if s.advanced_schedule and s.advanced_schedule.week_days:
        week_days = list(s.advanced_schedule.week_days)
    return {
        "name": s.name,
        "is_enabled": s.is_enabled,
        "next_run": s.next_run,       # tz-aware datetime, or None
        "frequency": s.frequency,
        "start_time": s.start_time,   # tz-aware; carries the time-of-day
        "time_zone": s.time_zone,
        "week_days": week_days,
    }


def set_schedule_enabled(name, kind, enabled):
    client, c = _ctx(name)
    sn = schedule_name(name, kind)
    client.schedule.update(
        c["resource_group"], c["automation_account"], sn,
        ScheduleUpdateParameters(name=sn, is_enabled=enabled),
    )
    return get_schedule(name, kind)


def _runbook_params(c, kind):
    # Mirror the live job-schedule parameters (Automation lowercases keys anyway).
    return {
        "Action": _ACTION[kind],
        "ClusterName": c["cluster_name"],
        "SubscriptionID": c["subscription_id"],
        "resourcegroup": c["resource_group"],
    }


def oneoff_name(name, kind, run_at_ist):
    return f"{cluster_cfg(name)['cluster_name']}-oneoff-{_WORD[kind]}-{run_at_ist.strftime('%Y%m%d%H%M')}"


def create_oneoff(name, kind, run_at):
    """Create a OneTime schedule at run_at linked to the scaler runbook. Returns the schedule name."""
    client, c = _ctx(name)
    run_at_ist = run_at.astimezone(_IST)
    sn = oneoff_name(name, kind, run_at_ist)
    client.schedule.create_or_update(
        c["resource_group"], c["automation_account"], sn,
        ScheduleCreateOrUpdateParameters(
            name=sn,
            description=f"Saarthi one-off {_ACTION[kind]} for {c['cluster_name']}",
            start_time=run_at_ist,
            frequency="OneTime",
            time_zone=config.TZ,
        ),
    )
    client.job_schedule.create(
        c["resource_group"], c["automation_account"], str(uuid.uuid4()),
        JobScheduleCreateParameters(
            schedule=ScheduleAssociationProperty(name=sn),
            runbook=RunbookAssociationProperty(name=c["runbook"]),
            parameters=_runbook_params(c, kind),
        ),
    )
    return sn


def delete_schedule(name, sched_name):
    client, c = _ctx(name)
    try:
        client.schedule.delete(c["resource_group"], c["automation_account"], sched_name)
    except Exception:  # noqa: BLE001
        pass


def cleanup_oneoffs(name, kind=None, keep=None):
    """Delete this cluster's one-off schedules (optionally one kind), skipping `keep`."""
    client, c = _ctx(name)
    prefix = f"{c['cluster_name']}-oneoff-"
    kinds = [kind] if kind else [DOWN, UP]
    wanted = tuple(f"{prefix}{_WORD[k]}-" for k in kinds)
    for s in client.schedule.list_by_automation_account(c["resource_group"], c["automation_account"]):
        if s.name == keep:
            continue
        if s.name.startswith(wanted):
            delete_schedule(name, s.name)


def next_regular_occurrence(name, kind, after):
    """Next time the recurring schedule would fire strictly after `after` (tz-aware IST), or None."""
    s = get_schedule(name, kind)
    if not s["start_time"]:
        return None
    tz = ZoneInfo(s["time_zone"] or config.TZ)
    start = s["start_time"].astimezone(tz)
    allowed = {_WEEKDAY_NUM[d] for d in s["week_days"]} if s["week_days"] else set(range(7))
    after_tz = after.astimezone(tz)
    day = after_tz.date()
    for _ in range(60):
        cand = datetime.datetime(day.year, day.month, day.day, start.hour, start.minute, tzinfo=tz)
        if cand > after_tz and cand.weekday() in allowed:
            return cand
        day += datetime.timedelta(days=1)
    return None
