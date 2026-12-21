import os

BOT_NAME = os.environ.get("BOT_NAME", "Saarthi")
ALERT_CHANNEL = os.environ.get("ALERT_CHANNEL", "#devops-automation")
ALLOWLIST = {u.strip() for u in os.environ.get("ALLOWLIST", "").split(",") if u.strip()}
DATA_DIR = os.environ.get("DATA_DIR", "/opt/automation-hub/data")

# config/clusters.yaml lives beside the app/ package (one dir up from this file).
_APP_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLUSTERS_FILE = os.environ.get("CLUSTERS_FILE", os.path.join(_APP_ROOT, "config", "clusters.yaml"))

MAX_PAUSE_DAYS = int(os.environ.get("MAX_PAUSE_DAYS", "14"))
MAX_RESCHEDULE_DAYS = int(os.environ.get("MAX_RESCHEDULE_DAYS", "14"))
TZ = os.environ.get("TZ", "Asia/Kolkata")
KEY_VAULT_NAME = os.environ.get("KEY_VAULT_NAME")

# Azure rejects a OneTime schedule less than ~5 min out; keep a margin.
ONEOFF_MIN_LEAD_MIN = int(os.environ.get("ONEOFF_MIN_LEAD_MIN", "6"))
# How long after the moved/held slot to re-enable the regular schedule.
REENABLE_BUFFER_MIN = int(os.environ.get("REENABLE_BUFFER_MIN", "5"))

# ── Introspection (read-only Kubernetes) ───────────────────────────────────────
# The cluster Saarthi runs in uses the in-cluster ServiceAccount; other clusters
# load a read-only kubeconfig mounted at KUBECONFIG_DIR/<cluster>.
SELF_CLUSTER = os.environ.get("SELF_CLUSTER", "unified-dev")
KUBECONFIG_DIR = os.environ.get("KUBECONFIG_DIR", "/etc/saarthi/kubeconfigs")
K8S_TIMEOUT_SEC = int(os.environ.get("K8S_TIMEOUT_SEC", "15"))


def secret(env_name, kv_key):
    """Env var wins; otherwise pull from Key Vault with the VM's managed identity."""
    val = os.environ.get(env_name)
    if val:
        return val
    if KEY_VAULT_NAME:
        from azure.identity import DefaultAzureCredential
        from azure.keyvault.secrets import SecretClient

        client = SecretClient(f"https://{KEY_VAULT_NAME}.vault.azure.net", DefaultAzureCredential())
        return client.get_secret(kv_key).value
    raise RuntimeError(f"{env_name} not set and no KEY_VAULT_NAME to fall back on")


def slack_bot_token():
    return secret("SLACK_BOT_TOKEN", "slack-bot-token")


def slack_app_token():
    return secret("SLACK_APP_TOKEN", "slack-app-token")
