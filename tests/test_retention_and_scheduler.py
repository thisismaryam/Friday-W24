"""Retention (the 30-day cleanup, alone and inside the running app) and the scheduler behind it."""
import json
import os
import threading
import time

import pytest

from friday import retention
from friday.retention import cleanup_dated_lines, cleanup_jsonl, run_retention
from friday.scheduler import Scheduler
from friday.store import MetricsStore

NOW = 1_800_000_000
DAY = 86400


def write_rows(path, times):
    with open(path, "w") as f:
        for t in times:
            f.write(json.dumps({"time": t, "status": "ok", "latency_ms": 5, "model": "primary"}) + "\n")


def test_rows_older_than_30_days_are_deleted_and_newer_ones_kept(tmp_path):
    path = tmp_path / "m.jsonl"
    times = [NOW - 31 * DAY, NOW - 30 * DAY - 1, NOW - 30 * DAY, NOW - 29 * DAY, NOW - 1, NOW]
    write_rows(path, times)
    out = cleanup_jsonl(str(path), NOW, 30)
    assert out == {"kept": 4, "dropped": 2}
    assert [json.loads(l)["time"] for l in open(path)] == times[2:]      # exactly 30 days old is still kept


def test_cleanup_is_a_noop_when_nothing_is_old_and_safe_when_the_file_is_missing(tmp_path):
    path = tmp_path / "m.jsonl"
    write_rows(path, [NOW - 5, NOW - 4])
    before = path.read_bytes()
    assert cleanup_jsonl(str(path), NOW, 30) == {"kept": 2, "dropped": 0}
    assert path.read_bytes() == before
    assert cleanup_jsonl(str(tmp_path / "nope.jsonl"), NOW, 30) == {"kept": 0, "dropped": 0}


def test_cleanup_drops_lines_it_cannot_age_and_leaves_no_temp_file(tmp_path):
    path = tmp_path / "m.jsonl"
    path.write_text('{"time": %d, "status": "ok"}\nnot json\n{"status": "ok"}\n' % NOW)
    assert cleanup_jsonl(str(path), NOW, 30) == {"kept": 1, "dropped": 2}
    assert sorted(os.listdir(tmp_path)) == ["m.jsonl"]


def test_a_different_retention_period_is_respected(tmp_path):
    path = tmp_path / "m.jsonl"
    write_rows(path, [NOW - 9 * DAY, NOW - 6 * DAY])
    assert cleanup_jsonl(str(path), NOW, 7) == {"kept": 1, "dropped": 1}


def test_dated_lines_with_their_continuation_lines(tmp_path):
    path = tmp_path / "friday.log"
    old = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(NOW - 40 * DAY))
    new = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(NOW - 1 * DAY))
    path.write_text(f"{old}Z ERROR boom\nTraceback (most recent call last):\n  File x\n{new}Z INFO fine\n  detail of fine\n")
    assert cleanup_dated_lines(str(path), NOW, 30) == {"kept": 2, "dropped": 3}
    assert path.read_text() == f"{new}Z INFO fine\n  detail of fine\n"


def test_alerts_md_keeps_its_header_and_recent_entries(tmp_path):
    path = tmp_path / "ALERTS.md"
    old = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - 45 * DAY))
    new = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - 2 * DAY))
    path.write_text(f"# FRIDAY alerts\n\nHeader text.\n\n- {old} **PAGE** old\n- {new} **TICKET** recent\n")
    assert cleanup_dated_lines(str(path), NOW, 30)["dropped"] == 1
    text = path.read_text()
    assert "Header text." in text and "recent" in text and "old" not in text.replace("Header", "")


def test_run_retention_cleans_every_file_FRIDAY_writes(settings):
    os.makedirs(settings.data_dir, exist_ok=True)
    write_rows(settings.metrics_path, [NOW - 40 * DAY, NOW - 3])
    store = MetricsStore(settings.metrics_path)
    out = run_retention(settings, store, now=NOW)
    assert out["metrics"] == {"kept": 1, "dropped": 1}
    assert out["log"] == {"kept": 0, "dropped": 0} and out["alerts"] == {"kept": 0, "dropped": 0}


def test_cleanup_does_not_lose_a_row_written_while_it_runs(settings):
    os.makedirs(settings.data_dir, exist_ok=True)
    write_rows(settings.metrics_path, [NOW - 40 * DAY] * 2000 + [NOW - 5] * 2000)
    store = MetricsStore(settings.metrics_path)
    stop, written = threading.Event(), []

    def writer():
        i = 0
        while not stop.is_set():
            store.append({"time": NOW - 1, "status": "ok", "latency_ms": i, "model": "primary"})
            written.append(i)
            i += 1
    t = threading.Thread(target=writer)
    t.start()
    for _ in range(5):
        cleanup_jsonl(settings.metrics_path, NOW, 30, lock=store.lock)
    stop.set()
    t.join()
    kept = [r for r in store.read() if r["latency_ms"] != 0 or r["time"] == NOW - 1]
    assert len(store.read()) == 2000 + len(written)


# ---- the scheduler ---------------------------------------------------------------------------------------------

def test_scheduler_runs_jobs_on_their_interval_and_stops():
    hits = []
    s = Scheduler(tick=0.01)
    s.add("a", 0.03, lambda: hits.append(time.monotonic()))
    s.start()
    time.sleep(0.4)
    s.stop()
    n = len(hits)
    assert 5 <= n <= 20, n
    time.sleep(0.1)
    assert len(hits) == n, "it must stay stopped"
    assert s.jobs["a"]["runs"] == n


def test_a_job_that_raises_never_stops_the_loop_or_the_other_jobs():
    good = []
    s = Scheduler(tick=0.01)

    def bad():
        raise RuntimeError("boom")
    s.add("bad", 0.02, bad)
    s.add("good", 0.02, lambda: good.append(1))
    s.start()
    time.sleep(0.25)
    s.stop()
    assert s.jobs["bad"]["errors"] >= 3 and "boom" in s.jobs["bad"]["last_error"]
    assert len(good) >= 3


def test_run_now_false_waits_for_the_first_interval():
    t = [0.0]
    hits = []
    s = Scheduler(clock=lambda: t[0])
    s.add("later", 10, lambda: hits.append(1), run_now=False)
    s.add("now", 10, lambda: hits.append(2), run_now=True)
    s.run_due()
    assert hits == [2]
    t[0] = 10
    s.run_due()
    assert hits == [2, 1, 2]
