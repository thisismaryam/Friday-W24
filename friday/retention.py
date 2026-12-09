"""Retention: nothing older than 30 days is kept (metrics rows, the app log, ALERTS.md entries).

cleanup_* work on one file each and can be tested alone; run_retention does all three. Rewrites go to a temporary
file and replace the original in one step, so a crash half way never leaves a damaged file. The metrics store's lock is
held during the rewrite so a question answered at that moment is not lost.
"""
import calendar
import json
import os
import re
import time

DAY = 86400
_ISO = re.compile(r"^(?:- )?(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})")


def _line_time(line):
    """Seconds since 1970 for a line that starts with an ISO time in UTC (log lines and ALERTS.md bullets), else None."""
    m = _ISO.match(line)
    if not m:
        return None
    y, mo, d, h, mi, s = map(int, m.groups())
    try:
        return calendar.timegm((y, mo, d, h, mi, s))
    except (ValueError, OverflowError):
        return None


def _rewrite(path, keep_lines):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        f.writelines(keep_lines)
    os.replace(tmp, path)


def cleanup_jsonl(path, now=None, days=30, lock=None):
    """Drop the rows of a JSON-lines file whose "time" is more than `days` days before now. A line that is not JSON,
    or has no time, cannot be aged and is dropped too. Returns {"kept": n, "dropped": n}."""
    now = time.time() if now is None else now
    cutoff = now - days * DAY
    if not os.path.exists(path):
        return {"kept": 0, "dropped": 0}
    guard = lock if lock is not None else _NoLock()
    with guard:
        keep, dropped = [], 0
        with open(path, encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                try:
                    t = json.loads(line)["time"]
                except (ValueError, KeyError, TypeError):
                    dropped += 1
                    continue
                if t >= cutoff:
                    keep.append(line if line.endswith("\n") else line + "\n")
                else:
                    dropped += 1
        if dropped:
            _rewrite(path, keep)
    return {"kept": len(keep), "dropped": dropped}


def cleanup_dated_lines(path, now=None, days=30):
    """The same for a text file whose entries start with an ISO UTC time (the app log, ALERTS.md). A line with no time
    belongs to the entry above it (a traceback; the header of ALERTS.md is kept because nothing above it is old)."""
    now = time.time() if now is None else now
    cutoff = now - days * DAY
    if not os.path.exists(path):
        return {"kept": 0, "dropped": 0}
    keep, dropped, current_old = [], 0, False
    with open(path, encoding="utf-8", newline="") as f:
        for line in f:
            t = _line_time(line)
            if t is not None:
                current_old = t < cutoff
            if current_old:
                dropped += 1
            else:
                keep.append(line)
    if dropped:
        _rewrite(path, keep)
    return {"kept": len(keep), "dropped": dropped}


class _NoLock:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def run_retention(settings, store=None, now=None):
    """One retention pass over every file FRIDAY writes. Returns what was kept and dropped, per file."""
    days = settings.retention_days
    return {
        "metrics": cleanup_jsonl(settings.metrics_path, now, days, lock=store.lock if store else None),
        "log": cleanup_dated_lines(settings.app_log_path, now, days),
        "alerts": cleanup_dated_lines(settings.alerts_path, now, days),
    }
