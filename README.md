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
