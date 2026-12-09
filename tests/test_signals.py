"""The four signals, the SLO and the error budget, worked out by hand and compared."""
import math
import random

import pytest

from friday import signals
from friday.signals import budget, hourly, nearest_rank, summarize

NOW = 1_800_000_000 - (1_800_000_000 % 86400) + 43_200   # noon UTC, so "today" holds 12 hours of rows
H, D = 3600, 86400


def row(t, status="ok", ms=100, model="primary", **kw):
    return {"time": t, "status": status, "latency_ms": ms, "model": model, **kw}


def test_nearest_rank_matches_the_ops_recipe():
    assert nearest_rank([], 0.95) is None
    assert nearest_rank([5], 0.95) == 5
    xs = list(range(1, 21))                      # 20 values: ceil(0.95 * 20) - 1 = 18 -> the 19th
    assert nearest_rank(xs, 0.95) == 19
    assert nearest_rank(list(reversed(xs)), 0.95) == 19
    assert nearest_rank(list(range(1, 101)), 0.95) == 95
    assert nearest_rank([1, 2, 3, 4], 0.5) == 2


@pytest.mark.parametrize("seed", range(20))
def test_nearest_rank_is_always_a_member_and_ordered(seed):
    rng = random.Random(seed)
    xs = [rng.randint(1, 10_000) for _ in range(rng.randint(1, 300))]
    p50, p95 = nearest_rank(xs, 0.5), nearest_rank(xs, 0.95)
    assert p50 in xs and p95 in xs and p50 <= p95
    assert sum(1 for x in xs if x <= p95) >= 0.95 * len(xs) - 1e-9


def test_budget_in_answers_and_minutes_worked_by_hand(settings):
    # 2,000 questions in the 7 days, 15 of them failed, at a 99% promise
    rows = [row(NOW - 1 - i * 60, "error" if i < 15 else "ok") for i in range(2000)]
    b = budget(rows, NOW, 0.99, 7)
    assert b["total"] == 2000 and b["bad"] == 15
    assert math.isclose(b["answers_allowed_bad"], 20) and math.isclose(b["answers_remaining"], 5)
    assert math.isclose(b["minutes_budget"], 100.8)                      # 1% of 7 * 24 * 60
    assert math.isclose(b["minutes_spent"], 0.0075 * 10080)              # 0.75% failed -> 75.6 minutes
    assert math.isclose(b["remaining_share"], 0.25)
    assert b["policy"] == "careful"                                       # a quarter is not "more than a quarter"


def test_budget_policy_thresholds():
    def with_bad(n):
        return budget([row(NOW - i, "error" if i < n else "ok") for i in range(1000)], NOW, 0.99, 7)
    assert with_bad(0)["policy"] == "ship" and with_bad(7)["policy"] == "ship"      # 7 of 10 allowed: 30% left
    assert with_bad(8)["policy"] == "careful"
    assert with_bad(10)["policy"] == "freeze" and with_bad(40)["remaining_share"] < 0
    empty = budget([], NOW, 0.99, 7)
    assert empty["total"] == 0 and empty["remaining_share"] == 1.0 and empty["good_share"] is None


def test_budget_only_looks_at_its_window():
    rows = [row(NOW - 8 * D, "error") for _ in range(50)] + [row(NOW - 100, "ok") for _ in range(100)]
    assert budget(rows, NOW, 0.99, 7)["bad"] == 0


def test_hourly_buckets_add_up():
    rows = [row(NOW - 10), row(NOW - 20, "error"), row(NOW - H - 5), row(NOW - 23 * H - 30), row(NOW - 30 * H)]
    hs = hourly(rows, NOW, 24)
    assert len(hs) == 24 and hs[-1]["total"] == 2 and hs[-1]["errors"] == 1
    assert hs[-2]["total"] == 1 and sum(h["total"] for h in hs) == 4


def test_summary_of_a_healthy_day(settings):
    rng = random.Random(1)
    rows = [row(NOW - rng.randint(1, D - 1), ms=rng.randint(80, 400)) for _ in range(500)]
    s = summarize(sorted(rows, key=lambda r: r["time"]), NOW, settings)
    assert s["state"] == "ok" and s["reasons"] == []
    assert s["traffic"]["last_24h"] == 500
    assert s["errors"]["rate_7d"] == 0 and s["alert"]["level"] == "ok"
    assert s["latency"]["p95_ms_1h"] is None or s["latency"]["p95_ms_1h"] <= 400


def test_summary_with_no_rows_says_there_is_nothing_to_judge(settings):
    s = summarize([], NOW, settings)
    assert s["state"] == "nodata" and s["traffic"]["per_hour"] == 0 and s["latency"]["p95_ms_1h"] is None


def test_summary_goes_down_when_the_burn_rule_pages(settings):
    rows = [row(NOW - 3 * H - i) for i in range(100)] + [row(NOW - 60 - i, "error") for i in range(40)]
    s = summarize(sorted(rows, key=lambda r: r["time"]), NOW, settings)
    assert s["state"] == "down" and s["alert"]["level"] == "page" and "alert is firing" in s["reasons"][0]
    assert s["errors"]["rate_5m"] == 1.0 and s["errors"]["by_status_7d"]["error"] == 40


def test_summary_is_careful_for_a_nearly_empty_budget_slow_answers_or_a_full_quota(settings):
    base = [row(NOW - 2 * D - i) for i in range(1000)]
    near_empty = base + [row(NOW - 2 * D - 2000 - i, "error") for i in range(9)] + [row(NOW - 50)]   # 9 of 10 allowed
    s = summarize(sorted(near_empty, key=lambda r: r["time"]), NOW, settings)
    assert s["state"] == "careful" and any("budget" in r for r in s["reasons"])
    slow = base + [row(NOW - 100 - i, ms=9000) for i in range(30)]
    assert summarize(sorted(slow, key=lambda r: r["time"]), NOW, settings)["state"] == "careful"
    settings.daily_quota = 50
    quota = [row(NOW - 100 - i) for i in range(45)]
    s = summarize(quota, NOW, settings)
    assert s["state"] == "careful" and s["capacity"]["calls_today"] == 45 and any("daily limit" in r for r in s["reasons"])


def test_capacity_counts_only_todays_primary_calls(settings):
    start = signals.utc_day_start(NOW)
    rows = [row(start - 1), row(start + 5), row(start + 6, model="backup"), row(start + 7, model="none"), row(start + 8)]
    s = summarize(rows, NOW, settings)
    assert s["capacity"]["calls_today"] == 2


def test_summary_says_recovering_when_the_alert_is_open_but_the_last_questions_all_worked(settings):
    rows = [row(NOW - 3 * H - i) for i in range(100)] + [row(NOW - 300 - i, "error") for i in range(40)]
    rows += [row(NOW - 60 + i) for i in range(20)]                       # then 20 good answers
    s = summarize(sorted(rows, key=lambda r: r["time"]), NOW, settings)
    assert s["alert"]["level"] == "page" and s["recent_clean"] and s["state"] == "recovering"
    assert "last 20 questions all worked" in s["reasons"][0]
    rows.append(row(NOW - 1, "error"))                                    # one more failure: back to down
    s = summarize(sorted(rows, key=lambda r: r["time"]), NOW, settings)
    assert s["state"] == "down" and not s["recent_clean"]
    rows2 = [row(NOW - 60 + i) for i in range(19)]
    assert summarize(rows2, NOW, settings)["recent_clean"] is False       # fewer than 20 questions is not enough proof
