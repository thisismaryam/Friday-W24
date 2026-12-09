"""The practice incident, for real, on your own machine. No network, no key: the pretend model is the "model".

    python -m friday.practice --alerts ALERTS.md --evidence evidence/practice-incident

What it does, in this order (every time is the real clock; nothing is typed in by hand):
  1. starts the real FRIDAY server (uvicorn server:app) with its real timers, in a fresh data folder;
  2. sends synthetic traffic for a baseline;
  3. BREAKS the pretend primary model on purpose (python -m friday.ops fault primary down);
  4. keeps the traffic going until the real alert checker writes a PAGE line to the alerts file;
  5. follows RUNBOOK.md: say it is an incident, diagnose with `ops status`, switch to the backup, check answers work;
  6. fixes the cause (the pretend primary), switches back, checks again;
  7. saves the evidence: metrics rows, app log, notes with times, `ops status` output, dashboard snapshots, a summary.
The responder here is this script running the RUNBOOK's commands: there is no human, so the times measure the
machinery (timers, alert rule), not how fast a person reads a page.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request

from friday import traffic
from friday.monitor import iso
from friday.store import MetricsStore


class Notes:
    """RUNBOOK step 4: every step with the time it happened, as it happens."""

    def __init__(self, path):
        self.path = path
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        open(path, "w", encoding="utf-8").close()
        self.marks = {}

    def add(self, step, text, mark=None):
        t = time.time()
        if mark:
            self.marks[mark] = t
        line = f"{iso(t)}  [{step}] {text}"
        print(line, flush=True)
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
        return t


def ops(args, env):
    out = subprocess.run([sys.executable, "-m", "friday.ops", *args], env=env, capture_output=True, text=True, timeout=60)
    return (out.stdout + out.stderr).strip()


def get(url, timeout=10):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return r.read().decode("utf-8")


def alert_page_written(path):
    try:
        return any("**PAGE**" in line for line in open(path, encoding="utf-8"))
    except OSError:
        return False


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--alerts", default="data/practice/ALERTS.md", help="where the real checker writes (use ALERTS.md for the record)")
    ap.add_argument("--evidence", default="evidence/practice-incident")
    ap.add_argument("--data", default="data/practice")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--baseline", type=int, default=600)
    ap.add_argument("--seed", type=int, default=24)
    args = ap.parse_args(argv)

    root = os.getcwd()
    data = os.path.abspath(args.data)
    if os.path.basename(data) != "practice" or not data.startswith(root):
        sys.exit("refusing to clear a data folder that is not <repo>/.../practice")
    shutil.rmtree(data, ignore_errors=True)       # a fresh folder every run: it only ever holds the last practice run
    os.makedirs(data)
    alerts_path = os.path.abspath(args.alerts)
    os.makedirs(args.evidence, exist_ok=True)
    notes = Notes(os.path.join(args.evidence, "incident-notes.log"))

    env = dict(os.environ, FRIDAY_DATA_DIR=data, FRIDAY_ALERTS_PATH=alerts_path, FRIDAY_BACKEND="fake",
               FRIDAY_CHECK_EVERY_S="3", FRIDAY_TIMEOUT_S="5", FRIDAY_LOG_PATH=os.path.join(data, "friday.log"), NTFY_TOPIC="",
               PYTHONUNBUFFERED="1")
    base = f"http://127.0.0.1:{args.port}"
    server_log = open(os.path.join(data, "uvicorn.log"), "w", encoding="utf-8")
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "server:app", "--port", str(args.port), "--log-level", "info"],
                            env=env, stdout=server_log, stderr=subprocess.STDOUT)
    try:
        for _ in range(100):
            try:
                if json.loads(get(base + "/health"))["ok"]:
                    break
            except Exception:  # noqa: BLE001
                time.sleep(0.2)
        else:
            sys.exit("the server did not start")
        notes.add("setup", f"FRIDAY server up at {base} (pretend model, check every 3 s, timeout 5 s, alerts -> {args.alerts})")

        r = traffic.run(base, args.baseline, rate=60, seed=args.seed, retry_share=0.004)
        notes.add("baseline", f"synthetic traffic: {r['sent']} questions, {r['ok']} answered, {r['failed']} failed", "baseline_end")
        notes.add("baseline", "ops status:\n" + ops(["status"], env))

        # ---- the safe failure, on purpose ---------------------------------------------------------------------
        notes.add("BREAK", ops(["fault", "primary", "down"], env) + "   <- the failure we caused on purpose", "break")
        sent_during = failed_during = 0
        detected = None
        deadline = time.time() + 180
        while time.time() < deadline and detected is None:
            r = traffic.run(base, 10, rate=60, seed=args.seed + sent_during, retry_share=0.004)
            sent_during += r["sent"]
            failed_during += r["failed"]
            if alert_page_written(alerts_path):
                detected = notes.add("DETECT", f"the checker wrote a PAGE to {args.alerts} (after {sent_during} questions, {failed_during} failed)", "alert_seen")
        if detected is None:
            notes.add("BLOCKED", "no PAGE appeared within 180 s: the incident could not be completed")
            return 1
        page = [ln.strip() for ln in open(alerts_path, encoding="utf-8") if "**PAGE**" in ln][0]
        notes.add("DETECT", "alert line: " + page)

        # ---- RUNBOOK 1, 3: say it is an incident, tell people ---------------------------------------------------
        notes.add("1 declare", "operator takes charge of the incident (one-person team, so: I am the lead)")
        notes.add("3 tell people", "drafted for the friends' chat (practice: NOT actually sent): "
                  "\"FRIDAY is failing to answer. We know, I'm on it, next update in 15 minutes.\"")
        # ---- RUNBOOK 5 (look first) then 2: diagnose, then stop the harm ----------------------------------------
        status = ops(["status"], env)
        notes.add("5 diagnose", "ops status during the incident:\n" + status)
        open(os.path.join(args.evidence, "ops-status-during.txt"), "w", encoding="utf-8").write(status + "\n")
        open(os.path.join(args.evidence, "dashboard-during.html"), "w", encoding="utf-8").write(get(base + "/dashboard"))
        notes.add("2 switch", ops(["switch", "backup"], env), "switch")
        probe_out = ops(["probe", "--url", base], env)
        notes.add("2 verify", "ops probe after the switch:\n" + probe_out)
        if "5 of 5 probes worked" not in probe_out:
            notes.add("BLOCKED", "the backup model did not answer every probe")
            return 1
        notes.add("2 verify", "answers work again (5 of 5 probes answered by the backup model)", "recovered")
        r = traffic.run(base, 120, rate=60, seed=args.seed + 7, retry_share=0.004)
        notes.add("verify", f"traffic on the backup: {r['sent']} questions, {r['ok']} answered, {r['failed']} failed", "after_switch")
        after = ops(["status"], env)
        notes.add("verify", "ops status after the switch:\n" + after)
        open(os.path.join(args.evidence, "ops-status-after-switch.txt"), "w", encoding="utf-8").write(after + "\n")
        open(os.path.join(args.evidence, "dashboard-after-switch.html"), "w", encoding="utf-8").write(get(base + "/dashboard"))

        # ---- RUNBOOK 5: cause found and fixed, then back to the primary ----------------------------------------
        notes.add("5 cause", "the cause: the pretend primary model was set to 'down' (the fault we injected)")
        notes.add("5 fix", ops(["fault", "primary", "ok"], env), "fixed")
        notes.add("5 fix", ops(["switch", "primary"], env), "back_to_primary")
        notes.add("verify", "ops probe after switching back:\n" + ops(["probe", "--url", base], env))
        r = traffic.run(base, 60, rate=60, seed=args.seed + 9, retry_share=0.004)
        notes.add("verify", f"traffic back on the primary: {r['sent']} questions, {r['ok']} answered, {r['failed']} failed", "end")
        final = ops(["status"], env)
        notes.add("verify", "ops status at the end:\n" + final)
        open(os.path.join(args.evidence, "ops-status-final.txt"), "w", encoding="utf-8").write(final + "\n")
        time.sleep(4)                                    # one more checker pass, so the state is current
        open(os.path.join(args.evidence, "dashboard-final.html"), "w", encoding="utf-8").write(get(base + "/dashboard"))
        open(os.path.join(args.evidence, "summary-final.json"), "w", encoding="utf-8").write(json.dumps(json.loads(get(base + "/api/summary")), indent=2))
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
        server_log.close()

    # ---- the evidence, worked out from the real rows ---------------------------------------------------------------
    rows = MetricsStore(os.path.join(data, "metrics.jsonl")).read()
    t = notes.marks
    bad = [r for r in rows if r["status"] != "ok"]
    window = [r for r in rows if t["break"] <= r["time"] < t["recovered"]]
    summary = {
        "questions_total": len(rows), "failed_total": len(bad),
        "failed_by_status": {s: sum(1 for r in bad if r["status"] == s) for s in sorted({r["status"] for r in bad})},
        "break_at": iso(t["break"]), "alert_seen_at": iso(t["alert_seen"]), "recovered_at": iso(t["recovered"]),
        "seconds_break_to_alert_seen": round(t["alert_seen"] - t["break"], 1),
        "seconds_alert_seen_to_recovered": round(t["recovered"] - t["alert_seen"], 1),
        "seconds_break_to_recovered": round(t["recovered"] - t["break"], 1),
        "questions_between_break_and_recovery": len(window), "failed_between_break_and_recovery": sum(1 for r in window if r["status"] != "ok"),
        "first_failed_row_at": iso(min(r["time"] for r in bad)) if bad else None,
        "last_failed_row_at": iso(max(r["time"] for r in bad)) if bad else None,
        "p95_latency_ms_all": sorted(r["latency_ms"] for r in rows)[max(0, -(-len(rows) * 95 // 100) - 1)],
    }
    json.dump(summary, open(os.path.join(args.evidence, "run-summary.json"), "w", encoding="utf-8"), indent=2)
    for name in ("metrics.jsonl", "friday.log", "uvicorn.log"):
        shutil.copy(os.path.join(data, name), os.path.join(args.evidence, name))
    notes.add("evidence", "saved to " + args.evidence)
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
