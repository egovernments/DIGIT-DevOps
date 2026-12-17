import datetime
import json
import os

from app import config


def record(action, cluster, user, detail=None):
    os.makedirs(config.DATA_DIR, exist_ok=True)
    entry = {
        "ts": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "action": action,
        "cluster": cluster,
        "user": user,
        "detail": detail or {},
    }
    with open(os.path.join(config.DATA_DIR, "audit.jsonl"), "a") as f:
        f.write(json.dumps(entry) + "\n")
    return entry
