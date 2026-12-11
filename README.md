# FRIDAY, week 24: dashboards and alerts (starter)

This starter holds the two pieces of week 24 that are easiest to get subtly wrong, plus outlines for the three write-ups. Place it in this project's new repo, next to the FRIDAY code you copy from your earlier project.

Copy the files **inside** the `friday-w24` folder to the repo root—not the folder itself. The tests and Converge's checker import `alerts` and `redact` from the top level. If your repo already has a `requirements.txt`, `.gitignore`, or `.github/workflows/tests.yml`, keep yours, and add `pytest==8.3.5` to `requirements.txt` if it is missing.

| File | What it is |
| --- | --- |
| `alerts.py` | The alert checker: compares burn rates against your SLO and returns page, ticket, or ok. Has three TODOs. |
| `redact.py` | The log cleaner that runs before any write. Has five TODOs. |
| `tests/test_alerts.py`, `tests/test_redact.py` | Ready tests. They stay red until you finish the TODOs; each failure message names its TODO. |
| `OPS.md` | Outline: the four signals, your SLO and error budget, and your two alert rules. |
| `RUNBOOK.md` | Outline: what to do when the model is down or out of quota. |
| `postmortems/practice.md` | Outline: the blameless postmortem for your practice incident. |
| `.github/workflows/tests.yml` | The test workflow, matching your earlier FRIDAY repos. |

Each TODO names the week 24 deck that covers it.

## Run the tests

You need Python 3.12 or newer. In a terminal inside this folder, run:

```
python -m pip install -r requirements.txt
python -m pytest

```

On macOS or Linux, use `python3` if `python` is not found.

## What is still yours to build

* One row per question in SQLite or JSON Lines, written only after `redact()` cleans it.
* A timer that removes rows older than 30 days.
* The dashboard: the four signals and remaining budget, built from real rows.
* Running `check()` every few minutes and sending each page or ticket somewhere visible. Appending a line to `ALERTS.md` works for the practice run; week 24, deck 4 covers a free phone option.
* `docs/ops.png` (or `.svg`), the practice incident, and the three write-ups listed above.

Use only made-up sample data: emails at `example.com`, phone numbers from `07700 900000` to `07700 900999`, and published test cards such as `4242 4242 4242 4242`.

---

## What is in this repo now (the week 24 build)

FRIDAY's server, four signals, redacted storage, 30-day retention, dashboard, two alert rules, runbook, and a real practice incident. Starter files and tests remain unchanged except where TODOs asked for implementations.

| File | What it does |
| --- | --- |
| `alerts.py` | The starter's checker with TODOs completed (`burn_rate`, `alert`, `error_rate`, `check`), plus the streak rule (`bad_hour_streak`, `streak_alert`, `check_all`). |
| `redact.py` | The log cleaner: the five TODOs plus API secrets, international phones, cards with attached digits, and cue-phrase names. |
| `server.py` | FastAPI app with `POST /ask`, `GET /dashboard`, `GET /api/summary`, and `GET /health`; starts background timers. |
| `friday/service.py` | The answer path: takes one question, emits one metrics row, and decides status in one place. |
| `friday/store.py` | The sole writer to `data/metrics.jsonl`; whitelists fields and redacts text. |
| `friday/models.py`, `friday/switch.py` | Primary and backup models (live or pretend) and the switch file between them. |
| `friday/signals.py` | Traffic, p95 latency, errors, capacity, SLO, and error budget. |
| `friday/monitor.py` | Runs `check_all` and appends to `ALERTS.md` (and optionally sends a phone alert). |
| `friday/retention.py`, `friday/scheduler.py` | The 30-day cleanup job and the timer that runs it alongside the checker. |
| `friday/dashboard.py` | A self-contained HTML page showing whether FRIDAY meets the SLO. |
| `friday/ops.py` | Runbook CLI commands: `status`, `switch`, `probe`, `fault`, `check`, and `retention`. |
| `friday/practice.py`, `friday/traffic.py` | The practice incident runner and synthetic traffic generator. |
| `OPS.md`, `RUNBOOK.md`, `WRITEUP.md`, `postmortems/practice.md` | Write-ups filled in from the actual design and run. |
| `ALERTS.md`, `evidence/practice-incident/` | Output from the real checker, plus logs and rows from the practice run. |
| `docs/ops.svg` | The architecture diagram. |
| `tests/` | Starter tests plus tests for every added rule and module. |

### Run it

```
python -m pip install -r requirements.txt
python -m pytest                                   # no network, no key, writes only to temp folders
python -m uvicorn server:app --port 8000           # FRIDAY with the pretend model; open http://127.0.0.1:8000/dashboard
python -m friday.traffic --n 200 --rate 20         # in a second terminal: synthetic users
python -m friday.dashboard                         # or write dashboard.html from data/metrics.jsonl
python -m friday.practice --alerts ALERTS.md --evidence evidence/practice-incident   # re-run the practice incident

```

If you omit `--alerts ALERTS.md`, the practice run writes alerts to `data/practice/ALERTS.md` so re-runs leave the committed record untouched. To use the real model, copy `.env.example` to `.env`, set `FRIDAY_BACKEND=live`, and add your key (`.env` is gitignored; no keys are stored in Git).