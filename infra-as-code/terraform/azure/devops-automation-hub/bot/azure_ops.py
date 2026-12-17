import functools

import yaml
from azure.identity import DefaultAzureCredential
from azure.mgmt.automation import AutomationClient
from azure.mgmt.automation.models import ScheduleUpdateParameters

import config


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


def get_scale_down(name):
    c = cluster_cfg(name)
    s = _client(c["subscription_id"]).schedule.get(
        c["resource_group"], c["automation_account"], c["scale_down_schedule"]
    )
    return {"is_enabled": s.is_enabled, "next_run": s.next_run}


def set_scale_down(name, enabled):
    c = cluster_cfg(name)
    client = _client(c["subscription_id"])
    params = ScheduleUpdateParameters(name=c["scale_down_schedule"], is_enabled=enabled)
    client.schedule.update(
        c["resource_group"], c["automation_account"], c["scale_down_schedule"], params
    )
    return get_scale_down(name)
