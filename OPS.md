# FRIDAY in production: signals, promise, alerts

How FRIDAY is watched, what it promises, and when it bothers a human. Every choice below has its reason next to it,
because someone (you, in six months) will want to change one. The picture of the whole thing is `docs/ops.svg`.

Three words used throughout: a **question** is one call to `POST /ask`; its **row** is the one line of JSON that
call leaves in `data/metrics.jsonl`; a **bad** row is one whose status is anything but `ok`.

## The four signals

| Signal | What it measures for FRIDAY | How it is measured |
|---|---|---|
| Traffic | Questions per hour | Count of rows whose `time` is in the last hour (`friday/signals.py`). One row per question, so a count of rows is a count of questions. The dashboard also shows 24 hours and 7 days. |
| Latency | The 95th percentile (p95) of how long the asker waited, not the average | Sort the `latency_ms` of the last hour's rows; take the one at place `ceil(0.95 * n) - 1` (nearest rank). The dashboard calls it slow above 5 s. Give-ups count at the time they waited, so a stuck model shows up here too. |
| Errors | Crashes, failed answers, retries within 2 minutes, give-ups, and failed online checks | The `status` of a row. Anything that is not `ok` counts: `error` (the model failed or FRIDAY crashed), `giveup` (no answer within 20 s), `retry` (the same question again within 2 minutes), `eval_fail` (one answer in 20 is checked, and this one failed). |
| How full (capacity) | The free model's daily limit | Rows of the current UTC day whose `model` is `primary`, next to the limit (`FRIDAY_DAILY_QUOTA`, 1,000 a day). |

Why these choices:

- **A failed answer is an error.** A green server that returns "sorry, something went wrong" is not working for the
  asker. Counting only crashes would hide exactly the failures people feel (week 24, deck 1, "only-crashes").
- **The p95, not the average.** The average hides the slow tail that annoys people; 1 in 20 is a number a person recognises.
- **One status field, one place that decides it.** `Friday.ask` in `friday/service.py` is the only code that sets a
  status, in this order: `giveup`, `error`, `retry`, `eval_fail`, `ok`. The alert checker just asks "is it `ok`?"
  (that is `alerts.error_rate`, unchanged from the starter's contract).
- **A retry counts once, and only if FRIDAY thought the first answer was fine.** If a question failed and the asker
  tries again, the failure was already counted; counting the second go as another error would punish recovery. If
  the first answer was `ok` and they asked again within 2 minutes, that answer did not do its job: the new row is a
  `retry`. "Same question" means the same asker (the `user` field, if sent) and the same words after lower-casing
  and collapsing spaces.
- **The online check is a stand-in.** One answer in 20 (random, probability 1/20) is run through `evaluate()`:
  not empty, not an echo of an error, not over 8,000 characters. A real check (a second model, a rubric) would
  plug in at the same place. It is deliberately simple so it can run offline and be tested; it can only catch
  obviously broken answers, not subtly wrong ones.
- **Capacity counts requests, and the limit is an assumption.** Groq's rate-limits page lists the free tier for
  `openai/gpt-oss-120b` at 1,000 requests and 200,000 tokens per day (checked 2026-12-09; the numbers are
  per-account, so read your own console). FRIDAY counts requests only. At 200 tokens an answer the token limit
  would bind first, but token counts are not in the row (the brief's fields do not include them), so the
  dashboard can under-report how full the day is. If it matters, add a `tokens` field and count that instead.

## What is stored, and what is not

A row holds only: `time`, `status`, `latency_ms`, `model` (`primary`, `backup` or `none`), `qid`, `eval`
(`pass` or `fail`, only on the sampled 1 in 20) and `detail` (a short redacted reason, at most 200 characters).
`friday/store.py` drops any other field. **The question and the answer are never stored**, and neither is the
asker. `qid` is the first 12 hex digits of a SHA-256 of a random secret salt, the asker and the lower-cased
question: it lets a re-ask within 2 minutes be recognised without keeping the words. The salt lives in
`data/salt.txt` (not in Git); it is pseudonymous, not anonymous, which is why it still goes after 30 days.

Why not store the questions "for debugging"? Redaction below is good, but a list of names can never know every
name. The safest personal data is the data never written.

## The promise (SLO) and its error budget

**99% of questions get a working answer, counted over 7 days.** "Working" means status `ok`.

Why 99% and 7 days: it is the starter's number (the constant `SLO` in `alerts.py`); the week is short enough that a
bad day is still felt, and long enough that one bad hour is a small share. Why *no latency target in the promise*:
the brief asks for one promise about working answers; latency is watched (p95, warning above 5 s) and can become a
second promise once there is a month of data to choose a fair number from.

**The budget, worked out.** 1% of 7 days is 0.01 x 10,080 minutes = **100.8 minutes** of total outage. In answers
it is 1% of the questions asked in the window: with about 2,000 questions a week (the starter's example, and my
planning guess until there is a week of real traffic), **20 failed answers**. The dashboard computes both from the
real rows: the answers budget is `0.01 x questions in the window`; the minutes budget is the same share of the
window; minutes spent is `failed share x 10,080`. Two honest limits: the minutes figure treats failures as spread
evenly through time (a rough conversion, not a stopwatch), and with very little traffic the answers budget is a
fraction of one answer, so the first failure empties it. Read the percentage, not the decimals.

**What I do with it** (`signals.budget`, shown on the dashboard):

| Budget left | Policy |
|---|---|
| More than a quarter | Ship as normal. |
| Some, a quarter or less | Careful: only small, safe changes. |
| None | Freeze features and fix reliability until it is back. |

## Two alert rules

Both run inside `alerts.check_all`, every 5 minutes, from the timer in the running server (`friday/monitor.py`).
The numbers are the constants at the top of `alerts.py`; change them in both places.

1. **The burn rule (burn-based)**: `alerts.check`, exactly as the starter defines it. The *burn rate* is the share of
   failed answers divided by the allowed share (1%): 1 means exactly on budget, 14.4 means 14.4 times too fast.
   - **Page** when the last hour burns at 14.4 or more (14.4% of questions failed), **or** the last 6 hours burn at 6 or more.
   - **Ticket** when the last 3 days burn at 1 or more.
2. **The streak rule (streak-based)**: `alerts.streak_alert`. **Page** when each of the last **3 hours in a row**
   (hour windows ending now, an hour ago, two hours ago) burned at **3 or more** (3% failed), and each held at least
   5 questions. It exists for the slow leak the burn rule is too calm for: three hours at 4% never reaches 14.4
   in an hour or 6 in six, but it is a pattern, not a blip. The 5-question floor stops one failure in a quiet
   hour (1 of 1 = 100%) from counting as a bad hour.

If both rules would page, the burn rule is named in the alert (it is the faster one); if the burn rule only says
"ticket" and the streak says "page", the page wins.

**Why one bad hour never pages** (and what I must be straight about):

- A single hour has to fail at **14.4% or more** to page through the 1-hour window. With steady traffic (the usual
  case), a *mildly* bad hour (under that) cannot page at all: the 1-hour burn is *s*/1% for a bad share *s*, and the
  6-hour window holds that hour as a sixth of its questions, so its burn is about *s*/6/1%, which stays under 6
  until *s* passes 36%. `tests/test_alerts_rules.py` checks this on 40 random steady-traffic shapes (10 to 400
  questions an hour, the bad hour anywhere in 3 days) plus 20 cases of a *total* outage hour that ended 7 or more
  hours ago, which cannot page either.
- **The exception, which the practice incident hit**: if most of the last 6 hours' questions fall inside the bad
  hour (a quiet day, then a burst, or a service that has only just started), the 6-hour window is that hour, and a
  6% failure share pages. That is the rule working as designed (the failures are a large part of everything people
  recently asked), but it means "one bad hour" is only safe on steady traffic.
- The streak rule needs **three** bad hours, so by construction one cannot trip it.
- The 6-hour rule dilutes a one-hour blip by six; the 3-day ticket never wakes anyone (it is a line in a file).
- **But an hour at 100% failures right now does page**, because that is the starter's own rule and its own test
  (`test_a_fast_burn_now_pages`). "One bad hour never wakes me" is true for a bad hour, not for an hour in which
  nearly everything fails: that is what a page is for. If you want even that to wait, the way is a longer
  confirmation (page only if the 1-hour *and* 6-hour windows both agree), which changes the starter's contract, so
  I left it and am telling you instead.
- The practice incident paged through the **6-hour** window at a burn of 7.0, while the 1-hour burn (also 7.0)
  was under 14.4. With only minutes of history, the 1-hour and 6-hour windows hold the same questions, so the
  lower line trips first. In real life the 6-hour window averages in five quiet hours and is much harder to trip.

### Where a notification goes

1. A line appended to `ALERTS.md` (always). A page that keeps firing is written once, then again as a reminder
   after an hour, and a `RESOLVED` line is written when it clears.
2. Optionally a phone notification through [ntfy.sh](https://ntfy.sh) (free): set `NTFY_TOPIC` in `.env` to a long
   random topic name, install the ntfy app, subscribe. A page is priority 5, a ticket priority 3. This is the part
   that can actually wake you; it needs the network, so it never runs in tests, and **I could not test it
   end to end here** (see `postmortems/practice.md`).
3. The dashboard banner reads the same rows.

If you never set `NTFY_TOPIC`, a page is only a line in a file nobody is watching. Set it before relying on this.

## Redaction (`redact.py`)

Everything that reaches persistent storage passes through `redact()` first: the metrics store (`store.clean_row`
redacts every text field), the app log (`logsetup.RedactingFormatter` cleans each formatted line, tracebacks
included), `ALERTS.md` and the phone message (`monitor.append_alert`). It swaps: emails for `[EMAIL]`, Luhn-valid
card numbers for `[CARD]`, phone numbers for `[PHONE]`, names for `[NAME]`, API secrets for `[SECRET]`. Dates,
times and ticket numbers (`2026-12-09`, `09:14`, `INC-55012`, `T-1234`, `#8841`) survive. It is idempotent
(300 random mixtures of fragments checked twice).

Decisions, each with its reason:

- **Cards: Luhn plus a window search.** A 13-19 digit run is a card only if it passes the Luhn check, so order
  numbers survive. The search also finds a card with another number stuck to it (`order 12345 4242 4242 4242 4242`),
  which the starter's single `CARD` match would miss and leave exposed. The price: a long run of digits can contain
  a Luhn-valid stretch by chance, and it gets tagged. I chose to over-tag rather than leak. A 13-digit number that
  starts with 1 and has no spaces (a millisecond timestamp) is never a card.
- **Dates are set aside first**, so a run like `2026-12-09 2026-12-10` can never be read as a card or phone.
- **Phones: the starter's `PHONE`, plus** `+` numbers with brackets, dots or dashes, `00` and `0` prefixes, and US
  `415-555-xxxx`. Two numbers run together are tagged as one, never half-tagged. A 4-4-4-4 digit run that fails
  Luhn is a lookalike card and is left alone (the starter's test).
- **Names: three layers, and an honest limit.** (1) `NAMES` in `redact.py`, read on every call, whole words,
  any case (`noor` is Noor; `Adam` is not `Ada`). (2) `FRIDAY_EXTRA_NAMES` in `.env` for names that should not be in Git.
  (3) a name introduced by a cue: `my name is Sara`, `call me Omar`, `Dear Dr. Smith`, `Hi Omar`, `Mrs Khan`. **No
  regex can recognise an arbitrary name**, and I did not add a big first-names list because the starter's own test
  needs `Adam` to survive when `Ada` is listed. The real defence is above: questions and answers are never stored.
- **Secrets**: the shapes of the common provider keys (OpenAI-style, Anthropic-style, Groq, Cerebras, Google,
  Hugging Face, GitHub, AWS, Slack), JWTs, private-key blocks, `Bearer` and `Basic` headers, and
  `password` / `token` / `api_key` / `...key` assignments. The tests build their fake keys at run time
  (`"sk-" + "..."`) so no key-shaped text sits in the repo for the history scanner to trip on.
- `redact.py` keeps the starter's `EMAIL` pattern, which is slow on a very long run of letters, so `redact`
  skips it when there is no `@`, and every stored string is capped at 200 characters before it is cleaned.

## Retention

**Nothing older than 30 days is kept.** `friday/retention.py` has `cleanup_jsonl` (metrics rows, by their `time`)
and `cleanup_dated_lines` (the app log and `ALERTS.md`, by the ISO time that starts each entry; a line without a
time, such as a traceback, goes with the entry above it). `run_retention` does all three. Each rewrite goes to a
temporary file and replaces the original in one step, and the metrics store's lock is held, so a question answered
mid-cleanup is not lost (tested with a writer running during five cleanups).

**The real scheduled mechanism**: `friday/scheduler.py` is a small timer thread started by the server's start-up.
`server.py` registers two jobs: the alert checker every 5 minutes and the retention cleanup once a day and once
at start-up. A job that raises is logged and tried again; it cannot stop the others or the server.
`tests/test_monitor_dashboard_server.py::test_the_running_app_really_runs_retention_and_the_alert_check_on_a_timer`
starts the real app with 50 ms intervals and watches old rows disappear and a page appear. You can also run
`python -m friday.ops retention` by hand. A row exactly 30 days old is kept; one second older goes.

Why a thread inside the app rather than the operating system's scheduler: it works the same on Windows and on a host,
needs nothing installed, and is tested like any other code. Its weakness is that it only runs while the server runs:
if FRIDAY is stopped, nothing is cleaned and nothing is checked (a dead FRIDAY is the one thing this alerting
cannot see; see "What to watch next" in `WRITEUP.md`).

## The backup model

`friday/switch.py` is a one-word file (`data/model_switch.json`): `primary` or `backup`. The server reads it on every
question, so `python -m friday.ops switch backup` takes effect on the next question with no restart. The primary is
the free cloud model (`FRIDAY_BASE_URL`, `FRIDAY_MODEL`, key `GROQ_API_KEY`, as in week 23); the backup is a local
Ollama model by default (no key, no quota). I made the switch **manual**: an automatic fail-over would hide the
outage from the error signal and could flip back and forth. The steps are in `RUNBOOK.md`.

## Assumptions, in one list

- 99% over 7 days is the right promise; 2,000 questions a week is a planning guess until real data replaces it.
- Daily limit 1,000 requests (Groq's published free number on 2026-12-09); tokens are not counted.
- The online check is a simple stand-in for a real quality check.
- Times are UTC everywhere in files; the dashboard says UTC.
- Retries are matched in memory for 2 minutes; restarting the server forgets them (a retry across a restart is missed).
- The streak rule's `3 hours / burn 3 / 5 questions` are my choice, not the starter's. Three hours at burn 3 spends
  9 budget-hours of the week's 168 (5.4%), about the same share the 6-hour rule's 5% idea is aiming at.
- Fields in a row are the ones above; the course's project page was not in the repo, so if its field list differs, trim `FIELDS` in `store.py`.
