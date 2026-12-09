"""FRIDAY's alert tests. Run them from the folder that holds alerts.py:

    python -m pytest

Synthetic rows only, never the network. They fail until you fill in the TODOs in alerts.py, and each
message names the TODO to look at. Keep them when you change a rule in OPS.md, and add a test of your own
for every rule you add.
"""
import math

from alerts import alert, burn_rate, check, error_rate

H = 3600            # one hour, in seconds
NOW = 72 * H        # the checker runs at the end of three days of rows


def rows(bad_hours, fail=1.0, per_hour=20, total_hours=72):
    """Made-up rows: 20 questions an hour for 3 days. In each hour listed in bad_hours, the share `fail` of them fail."""
    out = []
    for h in range(total_hours):
        for i in range(per_hour):
            bad = h in bad_hours and i < per_hour * fail
            out.append({"time": h * H + i + 1, "status": "error" if bad else "ok"})
    return out


def test_burn_rate_is_the_error_rate_over_the_allowance():
    got = burn_rate(0.02, 0.99)
    assert math.isclose(got, 2), f"TODO 1 in alerts.py: 2% errors against a 1% allowance burns at 2, but burn_rate gave {got}."
    got = burn_rate(0.001, 0.999)
    assert math.isclose(got, 1), f"TODO 1: errors at exactly the allowance burn at 1, but burn_rate gave {got}."


def test_alert_pages_for_a_fast_burn():
    got = alert({"1h": 0.2, "6h": 0.04, "3d": 0.01}, 0.99)
    assert got == "page", f"TODO 2 in alerts.py: a 1-hour burn of 20 is over 14.4, so it pages, but alert said {got!r}."
    got = alert({"1h": 0.1, "6h": 0.07, "3d": 0.02}, 0.99)
    assert got == "page", f"TODO 2: a 6-hour burn of 7 is over 6, so it pages too, but alert said {got!r}."


def test_alert_makes_a_ticket_for_a_slow_burn_and_stays_calm_otherwise():
    got = alert({"1h": 0.03, "6h": 0.03, "3d": 0.03}, 0.99)
    assert got == "ticket", f"TODO 2 in alerts.py: a steady burn of 3 is too slow to page but over 1 for 3 days: a ticket, not {got!r}."
    got = alert({"1h": 0.005, "6h": 0.005, "3d": 0.005}, 0.99)
    assert got == "ok", f"TODO 2: burning at half speed is fine: 'ok', not {got!r}."


def test_a_burn_of_exactly_the_threshold_counts():
    got = alert({"1h": 0.0144, "6h": 0.0, "3d": 0.0}, 0.999)
    assert got == "page", f"TODO 2 in alerts.py: an hour at exactly 14.4 pages, but alert said {got!r}. In floats that burn is 14.399999999999986: compare with >= PAGE_1H - 1e-9."
    got = alert({"1h": 0.0, "6h": 0.0, "3d": 0.01}, 0.99)
    assert got == "ticket", f"TODO 2: 3 days at exactly the allowance burn at 1 (0.9999999999999991 in floats): a ticket, not {got!r}. Compare with >= TICKET_3D - 1e-9."


def test_error_rate_counts_only_its_window():
    r = rows({71}, fail=0.5)
    got = error_rate(r, NOW, H)
    assert math.isclose(got, 0.5), f"TODO 3 in alerts.py: half of the last hour's 20 questions failed, so the rate is 0.5, but error_rate gave {got}."
    got = error_rate(r, NOW, 72 * H)
    assert math.isclose(got, 10 / 1440), f"TODO 3: over 3 days, 10 of 1,440 questions failed, but error_rate gave {got}."
    got = error_rate([], NOW, H)
    assert got == 0.0, f"TODO 3: with no rows in the window the rate is 0.0, but error_rate gave {got}."


def test_a_fast_burn_now_pages():
    got = check(rows({70, 71}), NOW)
    assert got == "page", f"TODO 2 and 3 in alerts.py: every question of the last two hours failed, so check must page, but it said {got!r}."


def test_one_bad_hour_does_not_page():
    r = rows({71}, fail=0.1)
    assert math.isclose(error_rate(r, NOW, H), 0.1), "TODO 3 in alerts.py: 2 of the last hour's 20 questions failed, so its rate is 0.1."
    got = check(r, NOW)
    assert got != "page", f"One mildly bad hour (a burn of 10, under 14.4) must not wake anyone, but check said {got!r}."


def test_an_outage_that_ended_yesterday_pages_nobody():
    r = rows({30})
    assert math.isclose(error_rate(r, NOW, 72 * H), 20 / 1440), "TODO 3 in alerts.py: the 3-day window holds the outage hour: 20 of 1,440 failed."
    got = check(r, NOW)
    assert got != "page", f"The outage ended 41 hours ago, so the last hour and the last 6 hours are calm: no page, but check said {got!r}."


def test_a_slow_three_day_burn_makes_a_ticket():
    got = check(rows(set(range(72)), fail=0.05), NOW)
    assert got == "ticket", f"TODO 2 and 3 in alerts.py: 1 in 20 failing for 3 days burns at 5: too slow to page, but a ticket, not {got!r}."
