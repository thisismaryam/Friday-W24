"""FRIDAY's alert checker: turns the questions of the last few hours into "page", "ticket" or "ok".

Run the tests:   python -m pytest      (on a Mac or Linux: python3 -m pytest)

Fill in the TODOs, one at a time, and run the tests after each one: a red test names the TODO it is waiting for.
Each TODO says which week 24 lesson teaches it. Deck 2 (The slow leak) has the SLO, the error budget and the
burn rate; deck 1 (Green tests, angry users) has counting failed answers as errors.

Your SLO and your two alert rules live in OPS.md in words, and here as numbers. The numbers below are the SRE
workbook's. If you change a rule, change it in both places, and keep the tests green.
"""

SLO = 0.99          # the promise in OPS.md: 99% of questions get a working answer
HOUR = 3600         # seconds in an hour

PAGE_1H = 14.4      # page when the last hour burns at least this fast ...
PAGE_6H = 6         # ... or when the last 6 hours burn at least this fast
TICKET_3D = 1       # make a ticket when the last 3 days burn at least this fast


def burn_rate(error_rate, slo=SLO):
    """How fast the error budget burns. 1 means exactly on budget; 14.4 means 14.4 times too fast."""
    # TODO 1 (deck 2, note "Alarm on how fast the budget burns"): return the error rate divided by
    #   the allowed error rate, which is 1 - slo. Example: burn_rate(0.02, 0.99) is 2.
    allowed = 1 - slo
    if allowed <= 0:  # a 100% promise has no budget: any error burns infinitely fast
        return float("inf") if error_rate > 0 else 0.0
    return error_rate / allowed


def alert(rates, slo=SLO):
    """rates holds the share of failed answers over the last "1h", "6h" and "3d", for example
    {"1h": 0.02, "6h": 0.01, "3d": 0.004}. Returns "page", "ticket" or "ok"."""
    # TODO 2 (deck 2, the same note, and the predict card "old-outage" after it): return "page" when
    #   burn_rate(rates["1h"], slo) is at least PAGE_1H, or burn_rate(rates["6h"], slo) is at least PAGE_6H.
    #   Otherwise return "ticket" when burn_rate(rates["3d"], slo) is at least TICKET_3D. Otherwise "ok".
    #   Check for a page first: a fast burn is a slow burn too, and it must wake you.
    #   Floats: 1 - 0.999 is not exactly 0.001, so burn_rate(0.0144, 0.999) is 14.399999999999986, a hair under
    #   14.4. Compare with a hair to spare, or an hour at exactly 14.4 never pages: burn >= PAGE_1H - 1e-9, and the
    #   same for PAGE_6H and TICKET_3D (deck 2, the code under "Alarm on how fast the budget burns").
    if burn_rate(rates["1h"], slo) >= PAGE_1H - 1e-9 or burn_rate(rates["6h"], slo) >= PAGE_6H - 1e-9:
        return "page"
    if burn_rate(rates["3d"], slo) >= TICKET_3D - 1e-9:
        return "ticket"
    return "ok"


def error_rate(rows, now, seconds):
    """The share of rows in the window that ends at now and is `seconds` long, whose status is not "ok".

    rows: one dict per question, like {"time": 1700000000, "status": "ok"}. time is in seconds since 1970.
    """
    # TODO 3 (deck 1, spot card "only-crashes": a failed answer counts as an error): keep the rows whose
    #   row["time"] is in the window, that is, now - seconds < row["time"] <= now. Count the kept rows
    #   whose row["status"] is not "ok", and divide by how many rows you kept.
    #   No rows in the window? Return 0.0, so nothing divides by zero.
    kept = [row for row in rows if now - seconds < row["time"] <= now]
    if not kept:
        return 0.0
    return sum(1 for row in kept if row["status"] != "ok") / len(kept)


def check(rows, now, slo=SLO):
    """The checker that runs every few minutes: "page", "ticket" or "ok" for the windows that end now.
    Only those windows count, so an outage that ended yesterday makes a ticket at most, never a page."""
    rates = {
        "1h": error_rate(rows, now, HOUR),
        "6h": error_rate(rows, now, 6 * HOUR),
        "3d": error_rate(rows, now, 72 * HOUR),
    }
    return alert(rates, slo)


# ---------------------------------------------------------------------------------------------------------------
# Rule 2: the streak rule (added in the week 24 build; OPS.md explains it). check() above is rule 1 and stays
# exactly as the starter defines it. The streak catches what the burn rule is too slow or too calm for: several
# hours in a row that are each a little bad, which no single window sees as a fast burn.
STREAK_HOURS = 3    # this many hourly windows in a row, each ending at now, now - 1h, now - 2h ...
STREAK_BURN = 3     # ... each burning at least this fast (3% errors against a 1% allowance) ...
STREAK_MIN_ROWS = 5  # ... and each holding at least this many questions, so a quiet hour of 1 failure is not a streak


def bad_hour_streak(rows, now, slo=SLO, burn=STREAK_BURN, min_rows=STREAK_MIN_ROWS, max_hours=STREAK_HOURS):
    """How many hourly windows in a row, counting back from now, burned at `burn` or faster (at most max_hours)."""
    streak = 0
    for k in range(max_hours):
        end = now - k * HOUR
        in_window = [r for r in rows if end - HOUR < r["time"] <= end]
        if len(in_window) < min_rows:
            break
        if burn_rate(error_rate(rows, end, HOUR), slo) < burn - 1e-9:
            break
        streak += 1
    return streak


def streak_alert(rows, now, slo=SLO):
    """"page" when the last STREAK_HOURS hours were each bad, else "ok". One bad hour can never make this page."""
    return "page" if bad_hour_streak(rows, now, slo) >= STREAK_HOURS else "ok"


def check_all(rows, now, slo=SLO):
    """Both rules together, for the running app: {"level": "page"|"ticket"|"ok", "rule": "burn"|"streak"|None,
    "trigger": the window that tripped it ("1h", "6h", "3d" or "3 hours in a row"),
    "rates": {"1h", "6h", "3d"}, "burns": {...}, "streak": hours}. When both rules page, the burn rule is the one named, since it is faster."""
    rates = {"1h": error_rate(rows, now, HOUR), "6h": error_rate(rows, now, 6 * HOUR),
             "3d": error_rate(rows, now, 72 * HOUR)}
    burns = {k: burn_rate(v, slo) for k, v in rates.items()}
    streak = bad_hour_streak(rows, now, slo)
    level, rule = check(rows, now, slo), "burn"    # rule 1 is the starter's check(), called as it is
    trigger = None
    if burns["1h"] >= PAGE_1H - 1e-9:
        trigger = "1h"
    elif burns["6h"] >= PAGE_6H - 1e-9:
        trigger = "6h"
    elif burns["3d"] >= TICKET_3D - 1e-9:
        trigger = "3d"
    if level != "page" and streak >= STREAK_HOURS:   # a ticket from the burn rule still gives way to a streak page
        level, rule, trigger = "page", "streak", f"{STREAK_HOURS} hours in a row"
    if level == "ok":
        rule = trigger = None
    return {"level": level, "rule": rule, "trigger": trigger, "rates": rates, "burns": burns, "streak": streak}
