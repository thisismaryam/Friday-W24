# Runbook: the model is down or out of quota

You are reading this because a PAGE line appeared in `ALERTS.md` (or on your phone, if `NTFY_TOPIC` is set), or the
dashboard says FRIDAY is NOT OK. The rules behind the page are in `OPS.md`. Practise this page before you need it:
`python -m friday.practice` runs it against a pretend model, and `postmortems/practice.md` is what happened when it was run.

All commands run from the repo root, in the same terminal setup as the server (same `.env`). They need no
network except the ones that talk to the real server on `127.0.0.1:8000` (or `FRIDAY_URL`).

| Command | What it does |
|---|---|
| `python -m friday.ops status` | Which model is answering, errors by kind, why they failed, the alert level, the last 10 questions |
| `python -m friday.ops switch backup` | Answer with the backup model, from the next question (`switch primary` to go back) |
| `python -m friday.ops probe` | Ask 5 test questions of the running server; shows who answered and how fast |
| `python -m friday.dashboard` | Write `dashboard.html` (or open `http://127.0.0.1:8000/dashboard` while the server runs) |

## 1. Say it is an incident, and who is in charge

FRIDAY has one operator, so the lead is **you**. Say it out loud or in writing, with the time, so it is a decision
and not a feeling: "I am the incident lead, started 14:05 UTC." Open the notes file (step 4) and write that as its
first line. If someone else is helping, the lead is whoever wrote that line first; the lead decides, the helper
checks and reports.

## 2. Stop the harm: switch to the backup

Do this **before** you look for the cause. People are getting failed answers now; the cause can wait ten minutes.

1. `python -m friday.ops switch backup`
2. `python -m friday.ops probe` and read the last line. You want `5 of 5 probes worked`, every one
   "answered by the backup model". That is the proof that answers work again.
3. If the probe fails, the backup is down too. The default backup is a local Ollama: start it (`ollama serve`;
   check the model is pulled: `ollama list` shows `qwen3:1.7b`, or whatever `FRIDAY_BACKUP_MODEL` says) and probe again.
   If it still fails there is no third model: say so in step 3's message, and go to step 5 on the primary.

Do not expect the alert or the red banner to clear now. They look back 1 and 6 hours, so they stay open while those
windows still hold the failures. Once the last 20 questions all work, the dashboard changes from NOT OK to
"recovering" and `ops status` shows `last 10 questions : 0 failed of 10`; the `RESOLVED` line in `ALERTS.md` comes
later, when the windows have forgotten the failures. Judge recovery by the probe and the last questions, not the banner.

## 3. Tell people

Post in the friends' chat (where FRIDAY's users are), at the start, once recovered, and at any time you promised:

> FRIDAY is failing to answer some questions. We know, we're on it. Next update at HH:MM.

Then, when recovered: "FRIDAY is answering again (on a backup model, so it may be slower or plainer). Cause still being
checked. Next update at HH:MM." Always name the next update's time, and keep it. Do not guess at a cause in public
until step 5 has found it.

## 4. Take notes with times

One line per step, as it happens, UTC, in a plain file: `postmortems/notes-YYYY-MM-DD.log` while the incident runs (the
practice run's notes are in `evidence/practice-incident/incident-notes.log`). Write what you saw and what you did,
and paste the output of `ops status` before and after each change. The postmortem is written from these lines, not from memory.

## 5. Once stable: find the cause

Look in this order:

1. `python -m friday.ops status`. The "why they failed" lines say it in words:
   - `down: ... HTTP 5xx / unreachable`: the provider (or the network) is down. Check the provider's status page.
   - `quota: ... HTTP 429`: the free daily or per-minute limit. The dashboard's Capacity tile shows how close the day was. It resets at the provider's day boundary; staying on the backup until then is the fix.
   - `giveup` (or `no answer within 20 s`): the model is too slow. Check the latency tile; the provider may be degraded.
   - `crash ...`: a bug in FRIDAY. Read `data/friday.log` around the first failure (it is already redacted).
   - `eval_fail` or `retry` only: answers arrive but are wrong or unwanted; it is a quality problem, not an outage.
2. The dashboard (`/dashboard`): when did the red start, and which kind of failure is it?
3. The alert line in `ALERTS.md`: which window tripped (`window=1h`, `6h`, `3d`) and how fast the budget is burning.
4. The rows themselves: `data/metrics.jsonl` (one line per question, only the fields in `OPS.md`).

When the primary is healthy again (a probe against it works; for the practice, `python -m friday.ops fault primary ok`
fixes the pretend model): `python -m friday.ops switch primary`, then `python -m friday.ops probe` again, and tell people.

## 6. The next day

Write a blameless postmortem in `postmortems/`: what happened, the timeline from your notes, what went well, what went
badly, and changes to the *system* (never to a person). Use `postmortems/practice.md` as the shape. Check the error
budget on the dashboard and apply the policy in `OPS.md`: with none left, freeze features until it recovers.
