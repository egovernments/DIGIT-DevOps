import json
import os
import threading

from app import config

_LOCK = threading.Lock()


def _path(fname="overrides.json"):
    os.makedirs(config.DATA_DIR, exist_ok=True)
    return os.path.join(config.DATA_DIR, fname)


def _read_file(fname):
    try:
        with open(_path(fname)) as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _write(data):
    tmp = _path() + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, _path())


def key(cluster, kind):
    return f"{cluster}|{kind}"


def _read():
    return _read_file("overrides.json")


def migrate_legacy():
    """Import the old pauses.json (scale-down pauses) once, then retire it."""
    legacy_path = _path("pauses.json")
    try:
        with open(legacy_path) as f:
            legacy = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return
    with _LOCK:
        data = _read()
        for cluster, p in legacy.items():
            data.setdefault(key(cluster, "down"), {
                "cluster": cluster, "kind": "down", "type": "pause",
                "reenable_at": p["resume_at"], "user": p.get("user"),
                "reason": p.get("reason"), "created_at": p.get("paused_at"),
                "oneoff": None, "when": None,
            })
        _write(data)
    os.replace(legacy_path, legacy_path + ".migrated")


def put(entry):
    with _LOCK:
        data = _read()
        data[key(entry["cluster"], entry["kind"])] = entry
        _write(data)


def remove(cluster, kind):
    with _LOCK:
        data = _read()
        data.pop(key(cluster, kind), None)
        _write(data)


def get(cluster, kind):
    return _read().get(key(cluster, kind))


def list_all():
    return _read()
