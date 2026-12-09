# FRIDAY, week 24: dashboards and alerts (starter)

This starter holds the two pieces of week 24 that are easiest to get subtly wrong, plus outlines for the
three write-ups. It goes into this project's new repo, next to the FRIDAY code you copy from your last project.

Copy the files **inside** the `friday-w24` folder to the top of the repo, not the folder itself: the tests, and
Converge's checker, import `alerts` and `redact` from the top. If the repo already has a `requirements.txt`, a
`.gitignore` or `.github/workflows/tests.yml`, keep yours, and add the line `pytest==8.3.5` to your
`requirements.txt` if it has no pytest line.

| File | What it is |
|---|---|
| `alerts.py` | The alert checker: burn rates against your SLO, page, ticket or ok. Three TODOs. |
| `redact.py` | The log cleaner that runs before anything is written. Five TODOs. |
| `tests/test_alerts.py`, `tests/test_redact.py` | Ready tests. Red until the TODOs are done; each message names its TODO. |
| `OPS.md` | Outline: the four signals, your SLO and its error budget, your two alert rules. |
| `RUNBOOK.md` | Outline: the model is down or out of quota. |
| `postmortems/practice.md` | Outline: the blameless postmortem of your practice incident. |
| `.github/workflows/tests.yml` | The tests workflow, the same as in your earlier FRIDAY repos. |

Each TODO names the week 24 deck that teaches it.

## Run the tests

You need Python 3.12 or newer. In a terminal, in this folder:

```
python -m pip install -r requirements.txt
python -m pytest
```

On a Mac or Linux, type `python3` if `python` is not found.

## What is still yours to build

- One row per question in SQLite or a JSON-lines file, written only after `redact()` has cleaned it.
- A timer that deletes rows older than 30 days.
- The dashboard: the four signals and the budget left, from real rows.
- Running `check()` every few minutes, and sending each page or ticket somewhere you will see it. A line
  appended to `ALERTS.md` is enough for the practice run; week 24, deck 4 names a free phone option.
- `docs/ops.png` (or `.svg`), the practice incident, and the three write-ups above.

Keep every sample value made up: emails at `example.com`, phone numbers from `07700 900000` to
`07700 900999`, and published test cards such as `4242 4242 4242 4242`.

---

## What is in this repo now (the week 24 build)

FRIDAY's server, its four signals, redacted storage, 30-day retention, a dashboard, two alert rules, a runbook and a
real practice incident. The starter's own files and tests are unchanged except where its TODOs said to fill them in.

| File | What it does |
|---|---|
| `alerts.py` | The starter's checker, TODOs filled (`burn_rate`, `alert`, `error_rate`, `check`), plus the streak rule: `bad_hour_streak`, `streak_alert`, `check_all` |
| `redact.py` | The log cleaner: the five TODOs plus API secrets, international phones, cards with numbers stuck to them, cue-phrase names |
| `server.py` | FastAPI: `POST /ask`, `GET /dashboard`, `GET /api/summary`, `GET /health`; starts the timers |
| `friday/service.py` | The answer path: one question in, one metrics row out, status decided in one place |
| `friday/store.py` | The only writer of `data/metrics.jsonl`; whitelists fields, redacts text |
| `friday/models.py`, `friday/switch.py` | Primary and backup models (real or pretend) and the file that switches between them |
| `friday/signals.py` | Traffic, p95 latency, errors, capacity, the SLO and the error budget |
| `friday/monitor.py` | Runs `check_all` and writes `ALERTS.md` (and optionally a phone notification) |
| `friday/retention.py`, `friday/scheduler.py` | The 30-day cleanup and the timer that runs it and the checker |
| `friday/dashboard.py` | One self-contained HTML page: is FRIDAY OK against the SLO |
| `friday/ops.py` | The runbook's commands: `status`, `switch`, `probe`, `fault`, `check`, `retention` |
| `friday/practice.py`, `friday/traffic.py` | The practice incident runner and the synthetic traffic |
| `OPS.md`, `RUNBOOK.md`, `WRITEUP.md`, `postmortems/practice.md` | The write-ups, filled from the real design and the real run |
| `ALERTS.md`, `evidence/practice-incident/` | What the real checker wrote, and the logs and rows of the practice run |
| `docs/ops.svg` | The architecture drawing |
| `tests/` | The starter's tests, plus tests for every rule and module added |

### Run it

```
python -m pip install -r requirements.txt
python -m pytest                                   # no network, no key, writes only to temp folders
python -m uvicorn server:app --port 8000           # FRIDAY with the pretend model; open http://127.0.0.1:8000/dashboard
python -m friday.traffic --n 200 --rate 20         # in a second terminal: synthetic users
python -m friday.dashboard                         # or write dashboard.html from data/metrics.jsonl
python -m friday.practice --alerts ALERTS.md --evidence evidence/practice-incident   # the practice incident, again
```

Without `--alerts ALERTS.md` the practice writes its alerts to `data/practice/ALERTS.md`, so a re-run does not change
the committed record. For the real model, copy `.env.example` to `.env`, set `FRIDAY_BACKEND=live` and your own key
(`.env` is gitignored; nothing in Git holds a key).
