import os

BOT_NAME = os.environ.get("BOT_NAME", "Automation Bot")
ALERT_CHANNEL = os.environ.get("ALERT_CHANNEL", "#devops-automation")
ALLOWLIST = {u.strip() for u in os.environ.get("ALLOWLIST", "").split(",") if u.strip()}
DATA_DIR = os.environ.get("DATA_DIR", "/opt/automation-hub/data")
CLUSTERS_FILE = os.environ.get("CLUSTERS_FILE", os.path.join(os.path.dirname(__file__), "clusters.yaml"))
MAX_PAUSE_DAYS = int(os.environ.get("MAX_PAUSE_DAYS", "14"))
TZ = os.environ.get("TZ", "Asia/Kolkata")
KEY_VAULT_NAME = os.environ.get("KEY_VAULT_NAME")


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
