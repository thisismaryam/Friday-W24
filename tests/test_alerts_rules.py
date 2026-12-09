"""Extra alert tests: both rules, on varied synthetic rows (seeded random, never the network).

The starter's tests/test_alerts.py is untouched. These cover what this build added or promised:
- one mildly bad hour never pages, for many traffic volumes and failure shares;
- the streak rule needs several bad hours in a row, so one bad hour never trips it;
- float edges, empty and sparse data, rows outside the window, statuses other than "error".
"""
import math
import random

import pytest

from alerts import (HOUR, PAGE_1H, SLO, STREAK_HOURS, bad_hour_streak, burn_rate, check, check_all, error_rate,
                    streak_alert)

NOW = 1_800_000_000  # an arbitrary "now", far from 0 so windows never touch negative times


def make_rows(rng, hours, per_hour, shares, statuses=("error",), now=NOW):
    """Rows for `hours` hours ending at now. shares[h] is the failure share of hour h (0 = oldest); a missing
    entry means 0. per_hour is a number or a callable(h, rng) -> count. Times are spread randomly in the hour."""
    out = []
    for h in range(hours):
        n = per_hour(h, rng) if callable(per_hour) else per_hour
        share = shares.get(h, 0.0)
        bad = round(n * share)
        start = now - (hours - h) * HOUR
        flags = [True] * bad + [False] * (n - bad)
        rng.shuffle(flags)
        for flag in flags:
            out.append({"time": start + rng.randint(1, HOUR), "status": rng.choice(statuses) if flag else "ok"})
    return out


# ---- burn_rate and error_rate edges ----------------------------------------------------------------------------

def test_burn_rate_edges():
    assert burn_rate(0.0) == 0.0
    assert math.isclose(burn_rate(0.01, 0.99), 1.0)
    assert math.isclose(burn_rate(1.0, 0.99), 100.0)
    assert burn_rate(0.0, 1.0) == 0.0 and burn_rate(0.01, 1.0) == float("inf")


def test_error_rate_window_is_open_at_the_start_and_closed_at_now():
    rows = [{"time": NOW - HOUR, "status": "error"}, {"time": NOW - HOUR + 1, "status": "ok"},
            {"time": NOW, "status": "error"}, {"time": NOW + 1, "status": "error"}]
    # (now - 1h, now] keeps the 2nd and 3rd rows only
    assert error_rate(rows, NOW, HOUR) == 0.5


@pytest.mark.parametrize("status", ["error", "retry", "giveup", "eval_fail", "crash", ""])
def test_every_status_that_is_not_ok_counts_as_an_error(status):
    rows = [{"time": NOW - 10, "status": status}, {"time": NOW - 20, "status": "ok"}]
    assert error_rate(rows, NOW, HOUR) == 0.5


# ---- one bad hour never wakes anyone ---------------------------------------------------------------------------

@pytest.mark.parametrize("seed", range(40))
def test_one_mildly_bad_hour_never_pages_for_any_traffic_volume(seed):
    rng = random.Random(seed)
    per_hour = rng.choice([10, 20, 37, 60, 120, 400])
    # the worst share that cannot page: just under 14.4% of the last hour (rounding to whole rows keeps it below)
    share = rng.uniform(0.0, 0.14)
    bad_hour = rng.choice([71, 70, 69, 68, 50, 30, 3])   # the bad hour can be any of the last 72
    rows = make_rows(rng, 72, per_hour, {bad_hour: share})
    got = check(rows, NOW)
    assert got != "page", f"seed {seed}: one hour at {share:.1%} of {per_hour} questions must not page, got {got!r}"
    assert check_all(rows, NOW)["level"] != "page"
    assert streak_alert(rows, NOW) == "ok"


@pytest.mark.parametrize("seed", range(20))
def test_one_bad_hour_ending_in_the_past_never_pages_even_when_total(seed):
    """A full outage hour that ended 2 or more hours ago leaves the 1h window calm, and the 6h window under 6."""
    rng = random.Random(1000 + seed)
    per_hour = rng.choice([20, 50, 100])
    rows = make_rows(rng, 72, per_hour, {rng.randint(0, 64): 1.0})   # hour 64 or older ended 7+ hours ago
    assert check(rows, NOW) != "page"
    assert check_all(rows, NOW)["level"] != "page"


def test_one_single_total_outage_hour_right_now_does_page():
    """Said plainly: the starter's rule pages for an hour that is bad enough (every question failed, burn 100)."""
    rng = random.Random(7)
    rows = make_rows(rng, 72, 30, {71: 1.0})
    assert check(rows, NOW) == "page"


def test_a_blip_of_a_few_failures_in_a_busy_hour_is_calm():
    rng = random.Random(8)
    rows = make_rows(rng, 72, 100, {71: 0.05, 70: 0.04, 40: 0.1})
    assert check(rows, NOW) in ("ok", "ticket")


# ---- the burn rule at its edges --------------------------------------------------------------------------------

def test_just_under_and_exactly_the_page_line():
    calm_before = [{"time": NOW - 2 * HOUR - i, "status": "ok"} for i in range(1000)]   # keeps the 6h window calm
    rows = [{"time": NOW - 1 - i, "status": "error" if i < 14 else "ok"} for i in range(100)] + calm_before
    assert check(rows, NOW) != "page"                                                       # 14% -> burn 14.0 < 14.4
    rows = [{"time": NOW - 1 - i, "status": "error" if i < 15 else "ok"} for i in range(100)] + calm_before
    assert check(rows, NOW) == "page"                                                       # 15% -> burn 15.0
    assert burn_rate(0.144, SLO) == pytest.approx(PAGE_1H)


def test_six_hour_burn_pages_even_when_the_last_hour_is_calm():
    rng = random.Random(3)
    rows = make_rows(rng, 72, 60, {66: 0.5, 67: 0.5, 68: 0.5, 69: 0.5, 70: 0.5})   # 5 of the last 6 hours half bad
    assert check(rows, NOW) == "page"


def test_empty_and_old_data_is_ok():
    assert check([], NOW) == "ok"
    assert check_all([], NOW)["level"] == "ok"
    old = [{"time": NOW - 100 * HOUR, "status": "error"} for _ in range(50)]
    assert check(old, NOW) == "ok"


def test_all_ok_rows_are_ok_for_any_volume():
    for per_hour in (1, 7, 90):
        rows = make_rows(random.Random(per_hour), 72, per_hour, {})
        assert check(rows, NOW) == "ok"


# ---- the streak rule -------------------------------------------------------------------------------------------

def test_three_bad_hours_in_a_row_make_the_streak_page():
    rng = random.Random(11)
    # 4% errors for the last 3 hours: burn 4 in each hour (>= 3), but the 1h burn 4 and the 6h burn 2 are calm
    rows = make_rows(rng, 72, 100, {69: 0.04, 70: 0.04, 71: 0.04})
    assert check(rows, NOW) != "page", "this is exactly the slow leak the burn rule is too calm for"
    assert bad_hour_streak(rows, NOW) == STREAK_HOURS
    assert streak_alert(rows, NOW) == "page"
    got = check_all(rows, NOW)
    assert got["level"] == "page" and got["rule"] == "streak"


@pytest.mark.parametrize("seed", range(25))
def test_a_gap_in_the_streak_breaks_it(seed):
    rng = random.Random(500 + seed)
    gap = rng.choice([69, 70, 71])
    shares = {h: 0.05 for h in (69, 70, 71)}
    shares[gap] = 0.0
    rows = make_rows(rng, 72, rng.choice([40, 100]), shares)
    assert bad_hour_streak(rows, NOW) < STREAK_HOURS
    assert streak_alert(rows, NOW) == "ok"


def test_two_bad_hours_are_not_a_streak():
    rows = make_rows(random.Random(5), 72, 100, {70: 0.2, 71: 0.2})
    assert bad_hour_streak(rows, NOW) == 2
    assert streak_alert(rows, NOW) == "ok"


def test_quiet_hours_cannot_make_a_streak():
    """One failure in a 3-row hour is 33% but only 3 questions: not enough to call an hour bad."""
    rows = []
    for k in range(3):
        end = NOW - k * HOUR
        rows += [{"time": end - 5, "status": "error"}, {"time": end - 9, "status": "ok"}, {"time": end - 11, "status": "ok"}]
    assert bad_hour_streak(rows, NOW) == 0
    assert streak_alert(rows, NOW) == "ok"


def test_check_all_agrees_with_check_when_the_streak_is_quiet():
    for seed in range(30):
        rng = random.Random(seed)
        rows = make_rows(rng, 72, rng.choice([5, 30, 80]), {h: rng.choice([0, 0, 0.01, 0.2]) for h in range(72)})
        full = check_all(rows, NOW)
        base = check(rows, NOW)
        if full["streak"] < STREAK_HOURS:
            assert full["level"] == base
        else:
            assert full["level"] == "page"


def test_check_all_reports_the_numbers_it_decided_on():
    rows = make_rows(random.Random(2), 72, 50, {71: 0.5})
    got = check_all(rows, NOW)
    assert set(got) == {"level", "rule", "trigger", "rates", "burns", "streak"}
    assert got["rates"]["1h"] == pytest.approx(error_rate(rows, NOW, HOUR))
    assert got["burns"]["1h"] == pytest.approx(got["rates"]["1h"] / (1 - SLO))


def test_a_streak_page_beats_a_burn_ticket():
    """3 bad hours (6%) after a rough day (4%) burn the 3-day window over 1 (a ticket) AND trip the streak (a page): the page wins."""
    rng = random.Random(21)
    rows = make_rows(rng, 72, 50, {**{h: 0.04 for h in range(30, 46)}, 69: 0.06, 70: 0.06, 71: 0.06})
    got = check_all(rows, NOW)
    assert check(rows, NOW) == "ticket"
    assert got["level"] == "page" and got["rule"] == "streak"


def test_check_all_names_the_window_that_tripped():
    calm = [{"time": NOW - 2 * HOUR - i, "status": "ok"} for i in range(1000)]
    # 1h at 20% (burn 20) pages through the 1-hour window
    hot = [{"time": NOW - 1 - i, "status": "error" if i < 20 else "ok"} for i in range(100)]
    assert check_all(hot + calm, NOW)["trigger"] == "1h"
    # 1h at 8% (burn 8, calm) but the 6h window at 7.3 pages through the 6-hour window: the practice incident's shape
    warm = [{"time": NOW - 1 - i, "status": "error" if i < 8 else "ok"} for i in range(100)]
    got = check_all(warm + [{"time": NOW - 2 * HOUR - i, "status": "ok"} for i in range(11)], NOW)
    assert got["level"] == "page" and got["trigger"] == "6h" and got["rule"] == "burn"
    assert check_all(calm, NOW)["trigger"] is None


def test_check_all_runs_the_starters_check_for_the_burn_rule(monkeypatch):
    import alerts
    monkeypatch.setattr(alerts, "check", lambda rows, now, slo=alerts.SLO: "ticket")
    assert alerts.check_all([], NOW)["level"] == "ticket"
