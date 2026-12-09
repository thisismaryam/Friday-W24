"""The four signals, the SLO and its error budget, worked out from the metrics rows. Pure functions: rows in,
numbers out, so the dashboard, the alert checker and the tests all agree.

Traffic   questions per hour               rows in the window, one row per question
Latency   p95 answer time                  nearest rank: sort the times, take place ceil(0.95 * n) - 1
Errors    share of rows whose status is not "ok" (error, retry, giveup, eval_fail)
Capacity  the primary model's calls today against its daily quota (UTC day)
"""
import math
import time as _time

import alerts

HOUR = 3600
DAY = 86400


def nearest_rank(values, p):
    """The nearest-rank percentile: sorted(values)[ceil(p * n) - 1]. None when there are no values."""
    if not values:
        return None
    return sorted(values)[math.ceil(len(values) * p) - 1]


def in_window(rows, now, seconds):
    return [r for r in rows if now - seconds < r["time"] <= now]


def count_errors(rows):
    return sum(1 for r in rows if r["status"] != "ok")


def hourly(rows, now, hours=24):
    """[{"start": ..., "total": n, "errors": n}] for the last `hours` hours, oldest first; hour k ends at now - k h."""
    out = []
    for k in range(hours - 1, -1, -1):
        end = now - k * HOUR
        chunk = [r for r in rows if end - HOUR < r["time"] <= end]
        out.append({"start": end - HOUR, "end": end, "total": len(chunk), "errors": count_errors(chunk)})
    return out


def utc_day_start(now):
    return now - (now % DAY)


def budget(rows, now, slo, days=7):
    """The error budget over the SLO window, in answers and in minutes.

    answers: the budget is (1 - slo) of the questions actually asked in the window; what is spent is the failed ones.
    minutes: the same share of the window's minutes. At 99% over 7 days, 1% of 10,080 minutes is 100.8 minutes of
             total outage. A share of failed answers e spends e / (1 - slo) of the budget, so e * window_minutes
             minutes of it are spent.
    """
    window = in_window(rows, now, days * DAY)
    total, bad = len(window), count_errors(window)
    allowed = (1 - slo) * total
    window_minutes = days * 24 * 60
    err = bad / total if total else 0.0
    minutes_budget = (1 - slo) * window_minutes
    minutes_spent = err * window_minutes
    # round: 1% of 2,000 is 20.000000000000004 in floats, which would make "exactly a quarter left" read as just over
    remaining_share = round(1 - (bad / allowed), 9) if allowed > 0 else (1.0 if bad == 0 else 0.0)
    return {
        "slo": slo, "days": days, "total": total, "bad": bad, "good": total - bad,
        "good_share": (total - bad) / total if total else None,
        "answers_allowed_bad": allowed, "answers_remaining": allowed - bad,
        "minutes_budget": minutes_budget, "minutes_spent": minutes_spent, "minutes_remaining": minutes_budget - minutes_spent,
        "remaining_share": remaining_share,
        "policy": "ship" if remaining_share > 0.25 else ("careful" if remaining_share > 0 else "freeze"),
    }


RECOVERED_AFTER = 20    # this many questions in a row, all fine, and FRIDAY counts as recovering


def summarize(rows, now, settings):
    """Everything the dashboard and `ops status` show."""
    hour = in_window(rows, now, HOUR)
    five = in_window(rows, now, 300)
    day = in_window(rows, now, DAY)
    today = [r for r in rows if r["time"] >= utc_day_start(now) and r["model"] == "primary"]
    by_status = {}
    for r in in_window(rows, now, settings.slo_days * DAY):
        by_status[r["status"]] = by_status.get(r["status"], 0) + 1
    evals = [r["eval"] for r in in_window(rows, now, settings.slo_days * DAY) if r.get("eval")]
    verdict_rows = alerts.check_all(rows, now, settings.slo)
    b = budget(rows, now, settings.slo, settings.slo_days)
    p95_hour = nearest_rank([r["latency_ms"] for r in hour], 0.95)
    quota_used = len(today) / settings.daily_quota if settings.daily_quota else 0.0

    newest = sorted(rows, key=lambda r: r["time"])[-RECOVERED_AFTER:]
    recent_clean = len(newest) == RECOVERED_AFTER and all(r["status"] == "ok" for r in newest)
    reasons, state = [], "ok"
    if not rows or not day:
        state = "nodata"
    if verdict_rows["level"] == "page" and recent_clean:
        # The alert looks back 1 and 6 hours, so it stays open long after the cause is fixed. Do not tell people
        # FRIDAY is down while their last questions all worked.
        state = "recovering"
        reasons = [f"the last {RECOVERED_AFTER} questions all worked, but the {verdict_rows['trigger']} alert window still holds the earlier failures"]
    elif verdict_rows["level"] == "page":
        state, reasons = "down", [f"an alert is firing ({verdict_rows['rule']} rule): people are getting failed answers"]
    else:
        if verdict_rows["level"] == "ticket":
            reasons.append("errors have been above the promise for days (a ticket is open)")
        if b["total"] and b["policy"] != "ship":
            reasons.append("the error budget is nearly used up" if b["policy"] == "careful" else "the error budget is used up")
        if quota_used >= 0.8:
            reasons.append(f"the free model's daily limit is {quota_used:.0%} used")
        if p95_hour is not None and p95_hour > settings.latency_warn_ms:
            reasons.append(f"answers are slow (p95 {p95_hour / 1000:.1f} s)")
        if reasons and state != "nodata":
            state = "careful"
    return {
        "now": now, "state": state, "reasons": reasons, "recent_clean": recent_clean,
        "traffic": {"per_hour": len(hour), "last_24h": len(day), "last_7d": b["total"]},
        "latency": {"p95_ms_1h": p95_hour, "p50_ms_1h": nearest_rank([r["latency_ms"] for r in hour], 0.5),
                    "p95_ms_24h": nearest_rank([r["latency_ms"] for r in day], 0.95), "warn_ms": settings.latency_warn_ms},
        "errors": {"rate_1h": count_errors(hour) / len(hour) if hour else 0.0,
                   "rate_5m": count_errors(five) / len(five) if five else 0.0, "total_5m": len(five),
                   "rate_7d": b["bad"] / b["total"] if b["total"] else 0.0, "by_status_7d": by_status,
                   "eval_sampled_7d": len(evals), "eval_failed_7d": evals.count("fail")},
        "capacity": {"calls_today": len(today), "daily_quota": settings.daily_quota, "used_share": quota_used},
        "budget": b, "alert": verdict_rows, "hourly": hourly(rows, now, 24),
    }


def now():
    return _time.time()
