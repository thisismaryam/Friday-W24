"""The metrics file: one JSON line per question, in data/metrics.jsonl. Nothing reaches the disk without passing
through redact(): this is the only writer.

The fields are the ones OPS.md names, and no others (anything else in a row is dropped):
  time        seconds since 1970 when the question arrived
  status      ok | error | retry | giveup | eval_fail        (everything but "ok" counts as an error)
  latency_ms  how long the asker waited, in whole milliseconds
  model       primary | backup | none                        (which model was called; "none" = no call was made)
  qid         12 hex digits from a salted hash of the question: lets a re-ask within 2 minutes be recognised
              without keeping the question
  eval        pass | fail                                    (only on the 1-in-20 sampled answers)
  detail      a short redacted note on why it failed         (at most 200 characters)
The question and the answer themselves are never stored.
"""
import json
import os
import threading

from redact import redact

STATUSES = ("ok", "error", "retry", "giveup", "eval_fail")
MODELS = ("primary", "backup", "none")
FIELDS = ("time", "status", "latency_ms", "model", "qid", "eval", "detail")
DETAIL_MAX = 200


def clean_row(row):
    """A row with only the allowed fields, checked, with every piece of text redacted. Raises ValueError for a row
    that cannot be stored (no time, unknown status)."""
    if "time" not in row or row.get("status") not in STATUSES:
        raise ValueError(f"not a metrics row: {row!r}")
    out = {"time": int(row["time"]), "status": row["status"],
           "latency_ms": max(0, int(round(row.get("latency_ms", 0)))),
           "model": row.get("model") if row.get("model") in MODELS else "none"}
    if row.get("qid"):
        out["qid"] = redact(str(row["qid"]))[:12]
    if row.get("eval") in ("pass", "fail"):
        out["eval"] = row["eval"]
    if row.get("detail"):
        out["detail"] = redact(str(row["detail"])[:DETAIL_MAX * 2])[:DETAIL_MAX]
    return out


class MetricsStore:
    def __init__(self, path):
        self.path = path
        self.lock = threading.RLock()

    def append(self, row):
        row = clean_row(row)
        line = json.dumps(row, separators=(",", ":")) + "\n"
        with self.lock:
            os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(line)
        return row

    def read(self):
        """Every row, oldest first. A missing file is no rows; a damaged line is skipped, never fatal."""
        rows = []
        with self.lock:
            if not os.path.exists(self.path):
                return rows
            with open(self.path, encoding="utf-8") as f:
                for line in f:
                    try:
                        row = json.loads(line)
                        if isinstance(row, dict) and "time" in row and "status" in row:
                            rows.append(row)
                    except ValueError:
                        continue
        return rows
