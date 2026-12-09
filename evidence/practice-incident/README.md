# Evidence from the practice incident

Produced by `python -m friday.practice --alerts ALERTS.md --evidence evidence/practice-incident` on 2026-12-09
(times in UTC). Nothing here was typed in by hand except this note.

| File | What it is |
|---|---|
| `incident-notes.log` | RUNBOOK step 4: every step with the real time it happened |
| `metrics.jsonl` | every question's row (880), exactly as the app stored it, after redaction |
| `friday.log` | the app's own log, redacted as it was written |
| `uvicorn.log` | the web server's log |
| `ops-status-*.txt` | `python -m friday.ops status` during the incident, after the switch, and at the end |
| `dashboard-*.html` | the dashboard page as it looked at those moments (the version of the page at that time) |
| `summary-final.json` | `GET /api/summary` at the end |
| `run-summary.json` | counts and gaps worked out from the rows by the runner |

The traffic is synthetic (made-up questions with made-up people), the model is the pretend model, and the
responder is the runner script executing the RUNBOOK's commands. See `postmortems/practice.md` for what that means.
