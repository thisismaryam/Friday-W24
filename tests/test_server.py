"""The running server: its routes, the backup switch taking effect without a restart, and the timers inside it.
Needs fastapi and httpx (requirements.txt); on a machine with only pytest this whole file is skipped, and the rest
of the suite still runs."""
import os
import time

import pytest

from friday import ops
from friday.store import MetricsStore

NOW = 1_800_000_000
H = 3600


def seed(settings, spec, now=NOW):
    store = MetricsStore(settings.metrics_path)
    for ago, status in sorted(spec, reverse=True):
        store.append({"time": now - ago, "status": status, "latency_ms": 50, "model": "primary"})
    return store


fastapi = pytest.importorskip("fastapi", exc_type=ImportError)
pytest.importorskip("httpx", exc_type=ImportError)
from fastapi.testclient import TestClient  # noqa: E402

import server  # noqa: E402


def client(settings, **kw):
    return TestClient(server.create_app(settings, run_scheduler=kw.pop("run_scheduler", False), **kw))


def test_health_ask_summary_and_dashboard_routes(settings):
    with client(settings) as c:
        assert c.get("/health").json() == {"ok": True}
        r = c.post("/ask", json={"question": "hello", "user": "noor@example.com"})
        assert r.status_code == 200 and r.json()["model"] == "primary"
        assert c.get("/api/summary").json()["traffic"]["last_24h"] == 1
        assert "FRIDAY" in c.get("/dashboard").text
        assert c.post("/ask", json={"question": ""}).status_code == 422
        assert c.post("/ask", json={"question": "x" * 2001}).status_code == 422
    assert "noor@" not in open(settings.metrics_path).read()


def test_a_broken_primary_gives_502_and_the_switch_fixes_it_without_a_restart(settings):
    with client(settings) as c:
        ops.set_fault(settings.fault_path, "down")
        r = c.post("/ask", json={"question": "hi"})
        assert r.status_code == 502 and r.json()["status"] == "error"
        ops.main_switch = None
        from friday import switch
        switch.set_active(settings.switch_path, "backup")
        r = c.post("/ask", json={"question": "hi again"})
        assert r.status_code == 200 and r.json()["model"] == "backup"


def test_a_slow_primary_gives_504(settings):
    from friday.models import PretendModel
    settings.request_timeout_s = 0.1
    ops.set_fault(settings.fault_path, "slow")
    models = {"primary": PretendModel("primary", settings.fault_path, slow_s=0.6), "backup": PretendModel("backup")}
    with client(settings, models=models) as c:
        r = c.post("/ask", json={"question": "hi"})
        assert r.status_code == 504 and r.json()["status"] == "giveup"


def test_the_running_app_really_runs_retention_and_the_alert_check_on_a_timer(settings):
    """The scheduled mechanism, end to end: start the app with short intervals and watch both jobs do their work."""
    settings.retention_every_s, settings.check_every_s = 0.05, 0.05
    now = time.time()
    store = seed(settings, [(40 * 86400, "ok"), (39 * 86400, "ok")], now=now)     # two rows older than 30 days
    seed(settings, [(3 * H + i, "ok") for i in range(200)] + [(20 + i, "error") for i in range(60)], now=now)
    app = server.create_app(settings, run_scheduler=True)
    with TestClient(app):                      # entering the client runs the lifespan: the timer starts
        deadline = time.time() + 5
        while time.time() < deadline:
            jobs = app.state.scheduler.jobs
            if jobs["retention"]["runs"] >= 2 and jobs["alert-check"]["runs"] >= 2 and os.path.exists(settings.alerts_path):
                break
            time.sleep(0.05)
    rows = MetricsStore(settings.metrics_path).read()
    assert all(r["time"] > now - 30 * 86400 for r in rows), "rows older than 30 days must be gone"
    assert len(rows) == 260
    assert "**PAGE**" in open(settings.alerts_path).read()
    assert app.state.scheduler.jobs["retention"]["errors"] == 0 and app.state.scheduler.jobs["alert-check"]["errors"] == 0
    assert not app.state.scheduler._thread.is_alive(), "the timer stops when the app stops"


def test_importing_the_server_creates_no_files_and_starts_no_thread(tmp_path, monkeypatch):
    import threading
    monkeypatch.chdir(tmp_path)
    before = threading.active_count()
    import importlib
    importlib.reload(server)
    assert os.listdir(tmp_path) == [] and threading.active_count() == before


