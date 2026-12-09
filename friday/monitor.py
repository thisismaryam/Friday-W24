"""The alert checker: runs both rules over the metrics rows every few minutes and says so, once, where you will see it.

Where a notification goes:
  1. a line appended to ALERTS.md (always),
  2. a phone notification through ntfy.sh, if NTFY_TOPIC is set (free; the topic name is the only secret: keep it in .env),
  3. the dashboard banner, which reads the same rows.
A page that keeps firing is written once, then again as a reminder after an hour, and a line says RESOLVED when it
clears: ALERTS.md reads like a log of changes, not a wall of repeats.
"""
import json
import os
import time
import urllib.request
from datetime import datetime, timezone

import alerts
from friday.store import MetricsStore
from redact import redact

HEADER = """# FRIDAY alerts

Written by the alert checker (`friday/monitor.py`), one line per change: a page, a ticket, a reminder or RESOLVED.
Times are UTC. What to do about a PAGE is in RUNBOOK.md; the rules are in OPS.md. Entries older than 30 days are
removed by the retention job.

"""


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _load_state(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"level": "ok", "since": None, "last_written": None}


def _save_state(path, state):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f)
    os.replace(tmp, path)


def describe(result, n_hour):
    r, b = result["rates"], result["burns"]
    return (f"1h: {r['1h']:.1%} failed (burn {b['1h']:.1f}, {n_hour} questions) | 6h: {r['6h']:.1%} (burn {b['6h']:.1f})"
            f" | 3d: {r['3d']:.1%} (burn {b['3d']:.1f}) | bad hours in a row: {result['streak']}")


def ntfy_send(topic, title, message, priority):
    """Phone notification via ntfy.sh. Runs only when NTFY_TOPIC is set; never in tests (they pass their own sender)."""
    req = urllib.request.Request(f"https://ntfy.sh/{topic}", data=message.encode("utf-8"), method="POST",
                                 headers={"Title": title, "Priority": str(priority), "Tags": "rotating_light"})
    urllib.request.urlopen(req, timeout=10).close()


def append_alert(path, line):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    new = not os.path.exists(path) or os.path.getsize(path) == 0
    with open(path, "a", encoding="utf-8", newline="\n") as f:
        if new:
            f.write(HEADER)
        f.write(redact(line) + "\n")


def run_check(settings, rows=None, now=None, send=ntfy_send):
    """One pass of the checker. Returns the line it wrote (a string) or None when there was nothing new to say."""
    now = time.time() if now is None else now
    rows = MetricsStore(settings.metrics_path).read() if rows is None else rows
    result = alerts.check_all(rows, now, settings.slo)
    n_hour = sum(1 for r in rows if now - 3600 < r["time"] <= now)
    state = _load_state(settings.state_path)
    level, before = result["level"], state.get("level", "ok")
    line = None
    if level != "ok" and (level != before or now - (state.get("last_written") or 0) >= settings.remind_every_s):
        kind = level.upper() if level != before else f"{level.upper()} (still firing)"
        line = f"- {iso(now)} **{kind}** rule={result['rule']} window={result['trigger']} {describe(result, n_hour)} -> see RUNBOOK.md"
        state.update(level=level, last_written=now, since=state.get("since") if level == before else now)
    elif level == "ok" and before != "ok":
        line = (f"- {iso(now)} **RESOLVED** was {before.upper()} since {iso(state['since']) if state.get('since') else '?'}"
                f" | {describe(result, n_hour)}")
        state.update(level="ok", last_written=now, since=None)
    elif level != "ok":
        state["level"] = level
    if line:
        append_alert(settings.alerts_path, line)
        if settings.ntfy_topic and level != "ok":
            try:
                send(settings.ntfy_topic, f"FRIDAY {level.upper()}", redact(line), 5 if level == "page" else 3)
            except Exception:  # noqa: BLE001 - a failed phone message must not stop the file record or the checker
                append_alert(settings.alerts_path, f"- {iso(now)} (could not send the phone notification)")
    _save_state(settings.state_path, state)
    return line
