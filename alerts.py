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
    return 0.0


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
    return "ok"


def error_rate(rows, now, seconds):
    """The share of rows in the window that ends at now and is `seconds` long, whose status is not "ok".

    rows: one dict per question, like {"time": 1700000000, "status": "ok"}. time is in seconds since 1970.
    """
    # TODO 3 (deck 1, spot card "only-crashes": a failed answer counts as an error): keep the rows whose
    #   row["time"] is in the window, that is, now - seconds < row["time"] <= now. Count the kept rows
    #   whose row["status"] is not "ok", and divide by how many rows you kept.
    #   No rows in the window? Return 0.0, so nothing divides by zero.
    return 0.0


def check(rows, now, slo=SLO):
    """The checker that runs every few minutes: "page", "ticket" or "ok" for the windows that end now.
    Only those windows count, so an outage that ended yesterday makes a ticket at most, never a page."""
    rates = {
        "1h": error_rate(rows, now, HOUR),
        "6h": error_rate(rows, now, 6 * HOUR),
        "3d": error_rate(rows, now, 72 * HOUR),
    }
    return alert(rates, slo)
