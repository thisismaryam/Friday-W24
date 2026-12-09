# How I made FRIDAY tell me when it is not OK (and only then)

*Draft. Numbers marked "run" come from one real 40-second practice run on 2026-12-09 with synthetic traffic and a
pretend model (`evidence/practice-incident/`). They show the machinery works; they are not a week of real use. The
section "Numbers after 24 hours" is waiting for those.*

FRIDAY answers questions. Until this week the only way I knew it was broken was someone telling me. Now it watches
itself against a promise, writes down what happened without writing down who asked, forgets after 30 days, and
sends me one message when it matters. Here is the whole thing in plain words.

## The picture, and where personal data is removed

![FRIDAY in production: the whole flow](docs/ops.svg)

```mermaid
flowchart LR
    P["A person asks"] --> S["FRIDAY server (POST /ask)"]
    SW["Backup model switch file: primary or backup"] -->|read on every question| S
    OP["You: ops switch backup"] --> SW
    S -->|primary| M1["Primary model: free cloud"]
    S -.->|when switched| M2["Backup model: local Ollama"]
    S --> R["redact() before ANY write"]
    R --> MET[("metrics.jsonl")]
    R --> LOG[("friday.log")]
    R --> AL[("ALERTS.md")]
    RET["Retention timer, daily: delete older than 30 days"] --> MET
    RET --> LOG
    RET --> AL
    MET --> D["Dashboard: is FRIDAY OK against the SLO?"]
    MET --> C["Alert checker, every 5 minutes: burn rule and streak rule"]
    C --> AL
    C -.->|page or ticket| PH["Your phone via ntfy.sh, if set"]
    AL -.-> RB["RUNBOOK.md: you follow it"]
    PH -.-> RB
    RB -.-> OP
```

Personal data is removed **in one place, before anything touches a disk**: `redact()` sits between FRIDAY and every
store (the metrics file, the app log, `ALERTS.md`, and the phone message). It swaps emails, card numbers, phone
numbers (international formats too), names and API keys for tags like `[EMAIL]`, and leaves dates, times and ticket
numbers alone. And the strongest protection is that the question and the answer are **never stored at all**: a row
is only a time, a status, a speed, which model answered, a scrambled id and a short redacted reason. A list of names
can never know every name, so I did not rely on it alone.

## The four signals, in plain words

- **Traffic:** how many questions an hour. *Run: 900 questions in about a minute of synthetic traffic.*
- **Latency:** how long the slowest 1 in 20 answers took (the p95, not the average, which hides the slow tail).
  *Run: p95 was 45 ms, because the pretend model answers instantly; a real model will be a different story.*
- **Errors:** anything that is not a working answer: a crash, a failed answer, a give-up after 20 seconds, someone
  asking the same thing again within 2 minutes, or a sampled answer (1 in 20) failing a quick check. A failed
  answer counts. *Run: 90 of 900 rows were bad (86 failed answers during the outage, 4 retries).*
- **Capacity:** how much of the free model's daily limit is used. *Run: 780 of the assumed 1,000 calls on the
  primary (Groq's published free number for gpt-oss-120b, which I checked on 2026-12-09; tokens are not counted).*

## The promise, and what it leaves me

**99% of questions get a working answer, over 7 days.** That leaves an **error budget** of 1%: 100.8 minutes of
total outage in a week, or about 20 failed answers if FRIDAY sees 2,000 questions a week (my guess until real data
replaces it). The dashboard shows how much is left, and the rule I wrote for myself is: more than a quarter left, ship;
some left, be careful; none left, freeze features and fix reliability.

## Two alert rules, and why one bad hour never wakes me

1. **Burn rule.** The *burn rate* is the share of failed answers divided by the 1% allowed. 1 means exactly on
   budget. I get a **page** when the last hour burns at 14.4 or more, or the last 6 hours at 6 or more, and a
   **ticket** (a line, no noise) when the last 3 days burn at 1 or more.
2. **Streak rule.** A **page** when each of the last **3 hours in a row** burned at 3 or more, with at least
   5 questions in each. It catches the slow leak the first rule is too calm for.

A single mildly bad hour cannot page: it would have to fail more than 14.4% of the questions to trip the one-hour
line, the six-hour line spreads it thin, and the streak needs three bad hours in a row. I tested that on 40 random
traffic shapes. I should be honest about what it does *not* mean: an hour where nearly everything fails does page,
which is what a page is for, and the six-hour line can trip on a mild hour if that hour holds most of the last six
hours' questions. That is what happened in the practice run.

## The practice incident

I broke the pretend primary model on purpose while synthetic users kept asking, and followed my own runbook.

- **18:25:31** the primary is set to "down". **18:25:34** the real checker writes a PAGE to `ALERTS.md` (three seconds
  later; the 6-hour window tripped at a burn of 8.6).
- **18:25:35** I switch to the backup; **18:25:36** five of five probe questions are answered by the backup. After
  the switch, no question failed. `ops status` read "down: pretend primary model is down (HTTP 503)" so finding the
  cause was reading one line. **18:25:44** back on the primary.
- **86 questions failed**, 71 of them before the page was written, 15 between the page and the switch.
- What went badly, honestly: the responder was a script, so the seconds are not human minutes; the phone
  notification was not tested; the alert stays open for hours after the fix because it looks back 1 and 6 hours (the
  dashboard now says "recovering" instead of "NOT OK" once the last 20 questions worked); and my first run, before
  the runbook existed, had to be thrown away. The full blameless postmortem is `postmortems/practice.md`.

## What to watch next

- **A dead FRIDAY is invisible to this.** The checker lives in the server; if the server is off, nothing checks and
  no row is written. I need an outside "is it up?" ping, and I do not have one.
- **The phone path.** Set `NTFY_TOPIC` and prove a page reaches my phone. Until then a page is a line in a file.
- **Latency and quota with a real model**, where the 5 s warning and the 1,000-a-day limit stop being made-up.
- **Tokens, not just requests,** for capacity, because 200,000 tokens a day can run out before 1,000 requests do.
- **Slow-model and out-of-quota incidents run live**, not just in unit tests.
- Whether the 99% over 7 days is the right promise once there is a month of data.

## Numbers after 24 hours

*To fill in tomorrow (2026-12-10): run FRIDAY for 24 hours with real use or `python -m friday.traffic`, then replace
this paragraph with the dashboard's real figures: questions per hour, p95, error rate, share of daily limit, error
budget left, and whether any alert fired.*

| Signal | After 24 h |
|---|---|
| Traffic (questions per hour, peak and typical) | _to fill_ |
| Latency (p95) | _to fill_ |
| Errors (share failed; by kind) | _to fill_ |
| Capacity (share of the daily limit) | _to fill_ |
| Error budget left (7 days) | _to fill_ |
| Alerts fired | _to fill_ |
