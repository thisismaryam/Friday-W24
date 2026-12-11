# FRIDAY alerts

Written by the alert checker (`friday/monitor.py`), one line per change: a page, a ticket, a reminder or RESOLVED.
Times are UTC. What to do about a PAGE is in RUNBOOK.md; the rules are in OPS.md. Entries older than 30 days are
removed by the retention job.

- 2026-12-09T18:25:34Z **PAGE** rule=burn window=6h 1h: 8.6% failed (burn 8.6, 653 questions) | 6h: 8.6% (burn 8.6) | 3d: 8.6% (burn 8.6) | bad hours in a row: 1 -> see RUNBOOK.md
- 2026-12-10T07:53:34Z **PAGE** rule=burn window=1h 1h: 100.0% failed (burn 100.0, 71 questions) | 6h: 100.0% (burn 100.0) | 3d: 100.0% (burn 100.0) | bad hours in a row: 1 -> see RUNBOOK.md
