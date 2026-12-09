"""The backup-model switch: a tiny file that says which model answers, "primary" or "backup".
The server reads it on every question, so flipping it takes effect at once, with no restart."""
import json
import os
import time

CHOICES = ("primary", "backup")


def get_active(path):
    try:
        with open(path, encoding="utf-8") as f:
            value = json.load(f).get("active")
        return value if value in CHOICES else "primary"
    except (OSError, ValueError, AttributeError):
        return "primary"


def set_active(path, which, now=None):
    if which not in CHOICES:
        raise ValueError(f"model must be one of {CHOICES}, not {which!r}")
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"active": which, "set_at": int(now if now is not None else time.time())}, f)
    os.replace(tmp, path)
    return which
