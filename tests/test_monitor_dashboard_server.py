"""The alert checker's notifications, the dashboard page and the ops commands. (The server is in test_server.py.)"""
import json
import os
import re
import time

import pytest

from friday import dashboard, monitor, ops, signals
from friday.monitor import run_check
from friday.store import MetricsStore

NOW = 1_800_000_000
H = 3600


def seed(settings, spec, now=NOW):
    """spec: [(seconds_ago, status), ...] -> written to the metrics file"""
    store = MetricsStore(settings.metrics_path)
    for ago, status in sorted(spec, reverse=True):
        store.append({"time": now - ago, "status": status, "latency_ms": 50, "model": "primary"})
    return store


def outage(n_ok=200, n_bad=60):
    return [(3 * H + i, "ok") for i in range(n_ok)] + [(30 + i, "error") for i in range(n_bad)]


# ---- the monitor ------------------------------------------------------------------------------------------------

def test_a_page_is_written_once_then_as_a_reminder_then_resolved(settings):
    seed(settings, outage())
    first = run_check(settings, now=NOW)
    assert first and "**PAGE**" in first and "rule=burn" in first and "RUNBOOK.md" in first
    assert run_check(settings, now=NOW + 60) is None, "a firing page must not repeat every few minutes"
    assert "(still firing)" in run_check(settings, now=NOW + settings.remind_every_s + 1)
    text = open(settings.alerts_path).read()
    assert text.startswith("# FRIDAY alerts") and text.count("**PAGE") == 2
    # a week later everything is old, the windows are empty, and it says so
    resolved = run_check(settings, now=NOW + 5 * 86400)
    assert resolved and "**RESOLVED**" in resolved and "was PAGE" in resolved
    assert run_check(settings, now=NOW + 5 * 86400 + 60) is None


def test_a_calm_system_writes_nothing(settings):
    seed(settings, [(i * 30, "ok") for i in range(100)])
    assert run_check(settings, now=NOW) is None
    assert not os.path.exists(settings.alerts_path)


def test_one_mildly_bad_hour_in_a_normal_three_days_writes_nothing(settings):
    normal = [(6 * H + i * 100, "ok") for i in range(2000)]                          # a busy, healthy 3 days
    bad_hour = [(i * 30 + 10, "error" if i < 5 else "ok") for i in range(100)]       # 5% failed in the last hour
    seed(settings, normal + bad_hour)
    assert run_check(settings, now=NOW) is None


def test_the_same_bad_hour_in_a_tiny_dataset_is_at_most_a_ticket_never_a_page(settings):
    seed(settings, [(H * 5 + i * 20, "ok") for i in range(200)] + [(i * 30 + 10, "error" if i < 5 else "ok") for i in range(100)])
    line = run_check(settings, now=NOW)
    assert line is None or "**PAGE**" not in line


def test_a_ticket_is_a_line_but_not_a_phone_notification(settings):
    settings.ntfy_topic = "my-topic"
    sent = []
    spec = [(i * 600, "error" if i % 25 == 7 else "ok") for i in range(432)]   # 4% over 3 days: burn 4, slow
    seed(settings, spec)
    line = run_check(settings, now=NOW, send=lambda *a: sent.append(a))
    assert line and "**TICKET**" in line
    assert sent and sent[0][3] == 3        # priority 3: shows up, does not shout


def test_the_phone_notification_only_goes_out_when_a_topic_is_set_and_is_redacted(settings):
    seed(settings, outage())
    sent = []
    run_check(settings, now=NOW, send=lambda *a: sent.append(a))
    assert sent == [], "no NTFY_TOPIC: nothing is sent"
    settings.ntfy_topic = "friday-test"
    os.remove(settings.state_path)
    run_check(settings, now=NOW, send=lambda topic, title, msg, prio: sent.append((topic, title, msg, prio)))
    assert sent and sent[0][0] == "friday-test" and sent[0][1] == "FRIDAY PAGE" and sent[0][3] == 5


def test_a_failing_phone_notification_does_not_break_the_checker(settings):
    settings.ntfy_topic = "t"
    seed(settings, outage())

    def boom(*a):
        raise OSError("no network")
    assert "**PAGE**" in run_check(settings, now=NOW, send=boom)
    assert "could not send" in open(settings.alerts_path).read()


def test_the_streak_rule_pages_through_the_checker(settings):
    spec = []
    for h in range(3):
        spec += [(h * H + 100 + i * 20, "error" if i < 8 else "ok") for i in range(100)]
    spec += [(4 * H + i * 5, "ok") for i in range(400)]            # lots of good answers before, so burn rates stay calm
    seed(settings, spec)
    line = run_check(settings, now=NOW)
    assert line and "**PAGE**" in line and "rule=streak" in line


def test_alert_lines_are_redacted(settings):
    monitor.append_alert(settings.alerts_path, "- 2026-01-01T00:00:00Z note for noor@example.com")
    assert "noor@" not in open(settings.alerts_path).read()


# ---- the dashboard ----------------------------------------------------------------------------------------------

def render(settings, spec, now=NOW):
    seed(settings, spec, now)
    return dashboard.build(settings, now=now)


def test_dashboard_is_one_self_contained_page(settings):
    page = render(settings, [(i * 120, "ok") for i in range(200)])
    assert page.startswith("<!DOCTYPE html>") and page.count("<html") == 1
    assert "<script" not in page and "src=" not in page and "<link" not in page and "@import" not in page
    assert not re.search(r"https?://", page), "no outside address of any kind"
    for word in ("Traffic", "Latency", "Errors", "Capacity", "error budget", "99%", "7 days"):
        assert word in page, word


def test_dashboard_says_ok_for_a_healthy_system(settings):
    page = render(settings, [(i * 120, "ok") for i in range(200)])
    assert "FRIDAY is OK" in page and "s-ok" in page and "NOT OK" not in page
    assert "100% of the error budget is left" in page


def test_dashboard_says_not_ok_during_an_outage_and_shows_the_numbers(settings):
    spec = outage()
    page = render(settings, spec)
    assert "FRIDAY is NOT OK" in page and "s-down" in page
    assert "alert is firing" in page
    assert "freeze features" in page                     # the budget is long gone
    assert "60 questions" in page or "(60 questions)" in page


def test_dashboard_with_no_data_does_not_crash_or_claim_health(settings):
    page = dashboard.build(settings, now=NOW)
    assert "No questions yet" in page and "FRIDAY is OK" not in page


def test_dashboard_escapes_what_it_shows(settings):
    monitor.append_alert(settings.alerts_path, "- 2026-01-01T00:00:00Z <script>alert(1)</script>")
    page = render(settings, [(10, "ok")])
    assert "<script>" not in page and "&lt;script&gt;" in page


def test_dashboard_numbers_match_the_signals(settings):
    spec = [(i * 100, "error" if i % 10 == 0 else "ok") for i in range(1, 300)]
    page = render(settings, spec)
    s = signals.summarize(MetricsStore(settings.metrics_path).read(), NOW, settings)
    assert f"{s['traffic']['per_hour']}</div>" in page
    assert f"{s['errors']['rate_1h'] * 100:.1f}%" in page


def test_dashboard_cli_writes_the_file(settings, tmp_path, monkeypatch):
    seed(settings, [(10, "ok")], now=int(time.time()))
    monkeypatch.setenv("FRIDAY_DATA_DIR", settings.data_dir)
    monkeypatch.setenv("FRIDAY_ALERTS_PATH", settings.alerts_path)
    out = tmp_path / "out" / "d.html"
    dashboard.main(["--out", str(out)])
    assert out.read_text(encoding="utf-8").startswith("<!DOCTYPE html>")


# ---- the ops commands ---------------------------------------------------------------------------------------------

def test_ops_status_shows_the_diagnosis(settings):
    store = MetricsStore(settings.metrics_path)
    for i in range(10):
        store.append({"time": NOW - i, "status": "error", "latency_ms": 5, "model": "primary",
                      "detail": "down: pretend primary model is down (HTTP 503)"})
    text = ops.status_text(settings, now=NOW)
    assert "answering model   : primary" in text and "10 questions, 10 failed" in text
    assert "10 x down: pretend primary model is down (HTTP 503)" in text and "primary/error=10" in text


def test_ops_commands_change_state_and_refuse_nonsense(settings, monkeypatch, capsys):
    monkeypatch.setenv("FRIDAY_DATA_DIR", settings.data_dir)
    assert ops.main(["fault", "primary", "down"]) == 0
    assert json.load(open(settings.fault_path)) == {"primary": "down"}
    assert ops.main(["switch", "backup"]) == 0
    assert json.load(open(settings.switch_path))["active"] == "backup"
    with pytest.raises(SystemExit):
        ops.main(["switch", "moon"])
    monkeypatch.setenv("FRIDAY_BACKEND", "live")
    assert ops.main(["fault", "primary", "down"]) == 2, "no fault injection against the real model"


def test_ops_probe_reports_who_answered(settings, monkeypatch):
    from friday import traffic
    calls = []

    def fake_post(url, question, user, timeout=30):
        calls.append(url)
        return (200, {"model": "backup", "latency_ms": 7}) if len(calls) != 2 else (502, {"detail": "down: x"})
    monkeypatch.setattr(traffic, "post_ask", fake_post)
    lines, ok = ops.probe("http://x", 3)
    assert not ok and "4 of" not in lines[-1] and lines[-1].strip() == "2 of 3 probes worked"
    assert "answered by the backup model in 7 ms" in lines[0] and "HTTP 502" in lines[1] and "down: x" in lines[1]


def test_the_traffic_generator_makes_unique_questions_except_deliberate_retries(monkeypatch):
    from friday import traffic
    seen = []
    monkeypatch.setattr(traffic, "post_ask", lambda url, q, user, timeout=30: (seen.append((q, user)) or (200, {})))
    out = traffic.run("http://x", 400, rate=0, seed=3, retry_share=0.0)
    assert out == {"sent": 400, "ok": 400, "failed": 0} and len(set(seen)) == 400
    seen.clear()
    traffic.run("http://x", 400, rate=0, seed=3, retry_share=0.1)
    repeats = len(seen) - len(set(seen))
    assert 20 <= repeats <= 60
    assert traffic.run("http://x", 5, rate=0, seed=1)["sent"] == 5


def test_dashboard_says_recovering_not_down_once_answers_work_again(settings):
    spec = [(3 * H + i, "ok") for i in range(200)] + [(300 + i, "error") for i in range(60)] + [(i, "ok") for i in range(25)]
    page = render(settings, spec)
    assert "FRIDAY is recovering" in page and "NOT OK" not in page and "s-recovering" in page
    assert "the 6h alert window still holds" in page or "alert window still holds" in page
