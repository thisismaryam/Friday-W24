# FRIDAY Week 24: dashboards, alerts and a practice incident

FRIDAY can now tell me when it is sick, instead of me finding out from a
broken answer. This week I gave it a metrics store, a dashboard, burn-rate
alerts, a redaction layer, a runbook, and a practice incident that I broke on
purpose and fixed by following my own runbook.

Repo: https://github.com/thisismaryam/Friday-W24

## What I built
- **Server and dashboard:** a FastAPI server with /ask, /dashboard,
  /api/summary and /health. The dashboard shows the four signals and the
  error budget.
- **Alerts (alerts.py):** the starter's burn-rate rule, plus one I added: a
  page when 3 hours in a row each burn the budget at 3x or more (with at
  least 5 questions in each hour, so one failure in a quiet hour doesn't count).
- **Redaction (redact.py):** removes emails, phone numbers (including
  international formats), card numbers, API secrets, listed names, and names
  introduced by cues like "my name is" before anything is stored.
- **Safe storage:** the metrics store writes only allowed fields (time,
  status, latency, model, question id, eval, detail). Questions and answers
  are never stored.
- **30-day retention:** old rows are deleted automatically on a timer.
- **Primary/backup model switch** controlled by a switch file, so a
  responder can move FRIDAY off a failing model in one step.
- **Docs:** OPS.md, RUNBOOK.md and a postmortem in postmortems/practice.md,
  all written from the real design and the real run. ALERTS.md is written by
  the alert checker itself.

## How it fits together

![FRIDAY in production: the whole flow](docs/ops.svg)

```mermaid
flowchart LR
    P["A person asks"] --> S["FRIDAY server (POST /ask)"]
    SW["Backup model switch file: primary or backup"] -->|read on every question| S
    OP["Me: ops switch backup"] --> SW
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
    MET --> C["Alert checker: burn rule and streak rule"]
    C --> AL
    C -.->|page or ticket| PH["My phone via ntfy.sh, if set"]
    AL -.-> RB["RUNBOOK.md"]
    PH -.-> RB
    RB -.-> OP
```

Personal data is removed in one place: `redact()` sits between FRIDAY and
every store (the metrics file, the app log, ALERTS.md and the phone message).

## The four signals and the promise, in plain words
- **Traffic:** questions per hour.
- **Latency:** how long the slowest 1 in 20 answers took (the p95, not the
  average, which hides the slow tail).
- **Errors:** anything that isn't a working answer: a crash, a failed answer,
  a give-up after 20 seconds, the same question asked again within 2 minutes,
  or a sampled answer (1 in 20) failing a quick check.
- **Capacity:** how much of the free model's daily limit is used.

**The promise (SLO):** 99% of questions get a working answer, over 7 days.
That leaves an error budget of 1%: 100.8 minutes of total outage a week, or
about 20 failed answers at 2,000 questions a week. More than a quarter of the
budget left, I ship; some left, I'm careful; none left, I freeze features and
fix reliability.

**Two alert rules.** The burn rate is the share of failed answers divided by
the 1% allowed. The burn rule pages when the last hour burns at 14.4x or the
last 6 hours at 6x, and opens a ticket (a line, no noise) when 3 days burn
at 1x. The streak rule pages after 3 bad hours in a row. One mildly bad hour
can't page on steady traffic: it would need more than 14.4% of the hour's
questions to fail, the 6-hour window spreads it thin, and the streak needs
three hours.

## The numbers

### Testing
| Check | Result |
|---|---|
| Local tests, Python 3.14 | 724 pass |
| Local tests, fresh Python 3.11 install from requirements.txt | 723 pass |
| GitHub Actions (Python 3.12, Ubuntu, network switched off) | green on 10 December |
| Starter tests that failed at the start | 16 failed, all pass now |
| Tests with the network blocked locally (loopback only) | pass |
| Secrets scan over the whole Git history | clean (run by Actions on every push) |
| Personal info in tracked files or history | none found |

### The practice incident (the run that follows the finished runbook)
| Measure | Result |
|---|---|
| Baseline traffic before the break | 600 questions, 600 answered |
| Time from break to page | 3 seconds |
| Time from page to switch | 1 second |
| Time from break to the backup answering 5 of 5 probes | 5.3 seconds |
| Questions that failed during the incident | 86 |
| Failed before the page | 71 |
| Failed between the page and the switch | 15 |
| Questions that failed after the switch | 0 |

### Two more practice runs on 10 December
I re-ran the incident twice to check the timing was not a one-off. Each run
wipes the previous run's data, so only Run B's raw rows survive on my machine
(they match the table below). Run A's numbers are from the runner's printed
summary. Neither run is committed to the repo.

| Measure | Run A | Run B |
|---|---|---|
| Time from break to page | 3 s | 3 s |
| Time from page to switch | 1 s | 2 s |
| Time from break to switch | 4 s | 5 s |
| Time from break to a working probe | 4.2 s | 6.3 s |
| Questions that failed in the outage | 67 | 98 |
| Failed before the page | 58 | 67 |
| Failed between the page and the switch | 9 | 31 |
| Failed after the switch | 0 | 0 |
| p95 latency, all questions | 45 ms | 44 ms |

The page came 3 seconds after the break every time. Two things have to
happen before it can: the checker has to run (every 3 seconds in the practice
runner), and enough questions have to fail to push the 6-hour burn over 6
(about 50 at this traffic rate). At this traffic rate both land at about the
same moment. The number of failures varied mostly with how long the responder
took to switch: Run B's extra second between page and switch cost 31 failed
questions, against 9 in Run A.

### Phone alert
- Direct test of ntfy.sh to my phone: delivered and buzzed.
- Alert from FRIDAY's own checker to my phone: not confirmed yet. The
  practice runner deliberately clears `NTFY_TOPIC`, so its pages only go to a
  file. To test the real path I need to run the server with `NTFY_TOPIC` set
  and make it page.

### Numbers after 24 hours
[Run FRIDAY for 24 hours, then copy these from the dashboard.]
| Signal | Value |
|---|---|
| Requests | [ ] |
| Success rate | [ ] % |
| Median latency | [ ] ms |
| p95 latency | [ ] ms |
| Errors | [ ] |
| Error budget left | [ ] % |
| Pages sent | [ ] |
| Cost per task | [ ] (the pretend model costs $0; real model not measured) |

## The practice incident, step by step
I broke the pretend primary model on purpose using synthetic traffic. The
real alert checker paged 3 seconds later. A script played the responder and
followed RUNBOOK.md: declare an incident, switch to the backup model, verify
with 5 probes, draft a message for people, diagnose the cause (HTTP 503 from
the primary), switch back, and verify again.

My first run did not count. I ran it before RUNBOOK.md was written, so it
couldn't follow it. It is still in git history (commit b0f787b). It exposed
two problems in FRIDAY, which I fixed afterwards:
1. The dashboard stayed "NOT OK" after recovery. It now shows "recovering".
2. Alert lines did not say which time window had tripped. They do now.

It also caught two problems in my practice tooling: the traffic generator was
making accidental retries, and the runner paused the synthetic users while the
responder worked, which hid failed answers.

Then I wrote the runbook properly and ran the whole incident again by
following it. That second run is the one in my evidence folder.

## What I learned
- Write the runbook before the incident, not during it. My first run worked
  mechanically, but without a runbook to follow it couldn't count as practice.
- The starter said "one bad hour never wakes me", but its own rule and test
  page an hour that is mostly failing. I kept the starter's behaviour and
  documented it in OPS.md. A mildly bad hour on steady traffic cannot page,
  and my tests check that. But the 6-hour window can trip on a mild hour if
  most of the last 6 hours' traffic fell inside it, which my practice run did.
- Most of the failed questions happen before the page, not after it. Even
  with a 3-second check in the practice runs, 58 to 71 questions failed
  before the page. The real server checks every 5 minutes, so in production
  far more would fail before anyone is told. Detection speed matters as much
  as the fix.
- Redaction cannot recognise names it has never seen. Not storing questions
  and answers at all is the protection that really works.
- Once answers work again, a dashboard that says "recovering" is more honest
  than one that still says "NOT OK", and more honest than "OK" while the
  6-hour window still holds the earlier failures.

## What I could not verify
- The alert reaching my phone from FRIDAY's own checker (see above).
- A real model: the slow-model and quota incidents are covered by unit tests
  only, not run live.
- Groq's free limit (about 1,000 requests/day) came from a web search of
  their published limits page. Tokens (about 200K/day) may run out first.
- Run A of the repeat runs: its raw data was overwritten by Run B.
- The practice incident used synthetic traffic and a pretend model, and a
  script played the responder. It is real but small.

## What I would do next
- Send a page from FRIDAY's own checker to my phone and time it.
- Run an incident with a real model and real traffic.
- Add alerting on token quota, not just request count.
- Shorten the production check interval from 5 minutes (it only reads a
  file, so checking every minute is cheap), to cut the failures that happen
  before the page.
- Let redaction catch more names without a giant built-in list (a big list
  would also catch ordinary words and names like "Adam" that the starter's
  test says must survive), for example by putting known users' names in
  `FRIDAY_EXTRA_NAMES`.
