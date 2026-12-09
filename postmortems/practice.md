# Practice incident: the primary model went down (on purpose), and the page and the switch worked

This is a **practice**: synthetic traffic, a pretend model, and a script playing the responder. Nobody real was
affected and nothing was sent to anyone. Every time and number below is from `evidence/practice-incident/`
(`incident-notes.log`, `metrics.jsonl`, `ops-status-*.txt`, `run-summary.json`) and `ALERTS.md`; times are UTC
(the machine's clock is UTC+5, so 18:25 UTC is 23:25 local). Re-run it with
`python -m friday.practice --alerts ALERTS.md --evidence evidence/practice-incident`.

## Summary

At 18:25:31 the pretend primary model was set to "down" on purpose while synthetic users kept asking. The real alert
checker, running on the server's own timer, wrote a PAGE to `ALERTS.md` three seconds later. Following `RUNBOOK.md`
in order, the lead switched to the backup model at 18:25:35, five of five probe questions were answered by the
backup at 18:25:36, the cause was read from `ops status` and fixed, and FRIDAY went back to the primary at 18:25:44.

## Impact

- **Who:** the synthetic users only. 900 questions were asked in the run.
- **For how long:** failed answers ran from 18:25:31 to 18:25:35, four seconds of wall clock.
- **How many failed:** 86 questions got no answer (status `error`, "down: pretend primary model is down (HTTP 503)").
  **71 of them were before the page was written, 15 between the page and the switch, and none after the switch.**
  Four more rows are `retry`: three were before the break and one after the switch-back, produced by the traffic
  generator's deliberate re-asks (0.4% of questions). They are not part of the outage.
- **Against the promise:** 90 of 900 rows are bad (10.0%) against a 1% allowance. That empties the 7-day error budget
  (the dashboard says 0% left, policy "freeze"), but the budget here is computed from 900 questions, so
  read it as "the budget works", not as a measure of harm.

## Timeline

All times 2026-12-09, UTC.

- 18:24:50 the server starts (real `uvicorn server:app`, pretend model, alert check every 3 s, give-up timeout 5 s).
- 18:25:29 baseline over: 600 questions, 600 answered. `ops status`: OK, burn 0.5 (the 3 retry rows), 50% of budget left.
- 18:25:31 **the failure is introduced on purpose** (`ops fault primary down`). Users keep asking for the whole run.
- 18:25:34 **the alert fires**: the checker writes `**PAGE** rule=burn window=6h ... 1h: 8.6% failed (burn 8.6, 653 questions)`
  to `ALERTS.md`. (Not on a phone: no `NTFY_TOPIC` was set.)
- 18:25:34 RUNBOOK 1: the lead (the script, standing in for one person) declares the incident and writes it in the notes.
- 18:25:34 RUNBOOK 4: `ops status` before any change: verdict DOWN, last 10 questions 10 failed of 10.
- 18:25:35 **RUNBOOK 2: `ops switch backup`.** FRIDAY answers with the backup model from the next question.
- 18:25:36 `ops probe`: 5 of 5 probes worked, all answered by the backup model (23 to 39 ms). **Answers work again.**
- 18:25:36 RUNBOOK 3: the message to friends is drafted (and, because this is a practice, not sent).
- 18:25:42 six seconds of live traffic on the backup: 75 questions, 0 failed.
- 18:25:43 `ops status`: verdict RECOVERING ("the last 20 questions all worked, but the 6h alert window still holds the
  earlier failures"); last 10 questions 0 failed of 10; "why they failed: 86 x down: pretend primary model is down (HTTP 503)".
- 18:25:43 RUNBOOK 5: the cause is read from that line: the primary is down, on every failed question.
- 18:25:44 the cause is fixed (`ops fault primary ok`) and FRIDAY is switched back (`ops switch primary`).
- 18:25:45 `ops probe` against the primary: 5 of 5 worked. 18:25:51 six more seconds of live traffic: 75 questions, 0 failed.
- 18:25:53 `ops status`: still alert PAGE, verdict RECOVERING. **No RESOLVED line was written during the run**: the 1-hour
  and 6-hour windows still hold the 86 failures and will for hours. RUNBOOK 6 (this document) is the next-day step.

From the break to the first working backup answer was 5.3 seconds, and from the page to the switch 1 second. Those
numbers measure the machinery (the timer, the alert rule, the switch), not a person: a script reads a page instantly.

## What went well

- **The real alert rule fired, by itself, three seconds after the break.** The checker is the same
  `alerts.check_all` and the same timer thread the production server runs; nothing was hand-triggered.
- **The runbook's steps worked as written**, in its order: declare, switch and prove it with a probe, tell people,
  then find the cause. Every command it names exists and produced the output it promises. The probe gave a clear
  yes-or-no proof that answers worked, without waiting for the banner.
- **The switch took effect on the next question with no restart**, and not one failed answer happened after it.
- **`ops status` named the cause** in plain words ("down: pretend primary model is down (HTTP 503)"), so diagnosis
  was reading one line, not searching logs.
- **No personal data reached storage.** The synthetic questions contained names, an email, a phone number, a card
  number and a ticket number; the 900 stored rows, the app log and `ALERTS.md` hold only the fields in `OPS.md`
  (checked by searching them for those values).
- **Dashboard and `ops status` agreed with the rows**, and during the switch the dashboard went NOT OK, then RECOVERING.

## What went badly

- **71 of the 86 failed answers happened before the page.** In this run the checker looks every 3 seconds and needed
  about 53 failed answers (8.6% of the 653 questions it counted, with the 3 baseline retries) to cross the 6-hour line;
  by the end of that second 71 had been stamped. In production the checker runs every 5 minutes, so
  the delay between a break and a page could be several minutes plus the time to accumulate enough failures. I did not
  measure that, and cannot from a 40-second run.
- **The page came from the 6-hour window at burn 8.6, while the 1-hour window (also 8.6) was under its 14.4 line.**
  With only minutes of history both windows hold the same questions, so the lower line trips first. This is not a
  fault, but it is not what the design says in prose ("a bad hour must be bad to page"), so `OPS.md` now says it.
- **The first run was thrown away.** I ran the incident once before `RUNBOOK.md` was filled in, with a different
  order of steps (it looked at `ops status` before switching), so it did not follow the runbook. It is still in Git
  history (commit `b0f787b`); this postmortem is about the second run, which did. The first run was still useful. It found
  four problems, fixed before the second: the dashboard and `ops status` kept saying NOT OK for hours after answers
  worked again (now "recovering", commit `991f5b5`); an alert line did not say which window tripped (now
  `window=6h`, the same commit); my traffic generator was making accidental "retries" that polluted the baseline; and my runner
  stopped the synthetic users while the "responder" worked, which hid 15 failed answers.
- **Nothing here woke anyone.** The page is a line in a file. The phone notification (`NTFY_TOPIC`, ntfy.sh) needs the
  network and a phone and was not exercised, so I cannot claim it works.
- **The people message was only drafted.** There is no real channel in the practice.
- **The responder was a script**, so no human reading time, hesitation or mistyping was tested.
- **Only a hard "down" was run live.** The slow model (give-ups), the out-of-quota case and a crash are covered by
  unit tests (`tests/test_store_and_service.py`, `tests/test_monitor_dashboard_server.py`) but were not run as live incidents.
- **The alert never went back to OK in the run**, so the RESOLVED line, the reminder after an hour and the
  de-duplication were only tested in unit tests (`test_a_page_is_written_once_then_as_a_reminder_then_resolved`), not live.

## Actions

| Action | Owner | Date |
|---|---|---|
| Name the window that tripped (`window=1h/6h/3d`) in every alert line, so the page says why | FRIDAY's operator | 2026-12-09, done (`991f5b5`) |
| Show "recovering" instead of "NOT OK" once the last 20 questions all worked, on the dashboard and in `ops status` | FRIDAY's operator | 2026-12-09, done (`991f5b5`) |
| Set `NTFY_TOPIC`, install the ntfy app, and trigger a real page to see it arrive on a phone; until then treat a page as "a line in a file" | FRIDAY's operator | not scheduled: needs a phone |
| Run the slow-model (`ops fault primary slow`) and out-of-quota (`quota`) variants live and add what they teach to this page | FRIDAY's operator | not scheduled |
