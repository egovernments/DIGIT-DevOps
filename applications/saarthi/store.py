import datetime
import json
import os
import threading

import config

_LOCK = threading.Lock()


def _path():
    os.makedirs(config.DATA_DIR, exist_ok=True)
    return os.path.join(config.DATA_DIR, "pauses.json")


def _read():
    try:
        with open(_path()) as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _write(data):
    tmp = _path() + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, _path())


def add_pause(cluster, resume_at, user, reason):
    with _LOCK:
        data = _read()
        data[cluster] = {
            "resume_at": resume_at.isoformat(),
            "user": user,
            "reason": reason,
            "paused_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        }
        _write(data)


def remove_pause(cluster):
    with _LOCK:
        data = _read()
        data.pop(cluster, None)
        _write(data)


def list_pauses():
    return _read()


def get_pause(cluster):
    return _read().get(cluster)
