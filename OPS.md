# FRIDAY in production: signals, promise, alerts

(Replace every line in brackets with your own words and numbers. Week 24, deck 1 teaches the four signals,
deck 2 the SLO, the error budget and the burn rate.)

## The four signals

| Signal | What it measures for FRIDAY | How it is measured |
|---|---|---|
| Traffic | [questions per hour] | [where the count comes from: the rows table, one row per question] |
| Latency | [the 95th percentile (p95) answer time, not the average] | [sorted times from the last hour; the time at place ceil(0.95 * n) - 1] |
| Errors | [crashes plus failed answers: retries within 2 minutes, give-ups, failed 1-in-20 online eval checks] | [which columns of a row count as a failure] |
| How full | [the free model's daily limit] | [model calls counted per day, next to the provider's published limit] |

## The promise (SLO) and its error budget

[One sentence, for example: 99% of questions get a working answer, counted over 7 days.]

[The budget, worked out: for example, with about 2,000 questions a week, 1% is 20 failed answers.]

[What you do with it: more than a quarter left, ship; some left, careful; none left, freeze and fix reliability.]

## Two alert rules

1. Page: [for example, the last hour burns at 14.4 or more, or the last 6 hours at 6 or more. Where the page goes.]
2. Ticket: [for example, the last 3 days burn at 1 or more. Where the ticket goes.]

Why one bad hour never pages: [in your words]

These numbers are the same as the constants at the top of `alerts.py`. Change both together.
