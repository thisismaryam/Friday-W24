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
import calendar
import json
import os
import shutil
import subprocess
import sys
import threading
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


class Load:
    """Synthetic users who keep asking while the incident is handled: traffic does not pause for the responder."""

    def __init__(self, base, seed, rate=30):
        self.base, self.seed, self.rate = base, seed, rate
        self.sent = self.failed = 0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True)

    def _loop(self):
        batch = 0
        while not self._stop.is_set():
            r = traffic.run(self.base, 5, rate=self.rate, seed=self.seed + batch, retry_share=0.004)
            self.sent += r["sent"]
            self.failed += r["failed"]
            batch += 1

    def start(self):
        self._thread.start()
        return self

    def stop(self):
        self._stop.set()
        self._thread.join(30)


def ops(args, env):
    out = subprocess.run([sys.executable, "-m", "friday.ops", *args], env=env, capture_output=True, text=True, timeout=60)
    return (out.stdout + out.stderr).rstrip()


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
        load = Load(base, args.seed + 100).start()          # the users carry on asking through the whole incident
        detected, deadline = None, time.time() + 180
        while time.time() < deadline and detected is None:
            time.sleep(0.2)
            if alert_page_written(alerts_path):
                detected = notes.add("DETECT", f"the checker wrote a PAGE to {args.alerts} (users so far since the break: {load.sent} questions, {load.failed} failed)", "alert_seen")
        if detected is None:
            load.stop()
            notes.add("BLOCKED", "no PAGE appeared within 180 s: the incident could not be completed")
            return 1
        page = [ln.strip() for ln in open(alerts_path, encoding="utf-8") if "**PAGE**" in ln][0]
        notes.add("DETECT", "alert line: " + page)

        # ---- RUNBOOK.md, step by step, in its order ------------------------------------------------------------
        notes.add("1 declare", "I am the incident lead (one-person team); incident started when the PAGE was written")
        before_switch = ops(["status"], env)             # step 4: ops status before each change goes in the notes
        notes.add("4 notes", "ops status before the first change:\n" + before_switch)
        open(os.path.join(args.evidence, "ops-status-during.txt"), "w", encoding="utf-8").write(before_switch + "\n")
        open(os.path.join(args.evidence, "dashboard-during.html"), "w", encoding="utf-8").write(get(base + "/dashboard"))
        notes.add("2 switch", ops(["switch", "backup"], env), "switch")
        probe_out = ops(["probe", "--url", base], env)
        notes.add("2 verify", "ops probe after the switch:\n" + probe_out)
        if "5 of 5 probes worked" not in probe_out:
            notes.add("BLOCKED", "the backup model did not answer every probe")
            load.stop()
            return 1
        notes.add("2 verify", "answers work again (5 of 5 probes answered by the backup model)", "recovered")
        notes.add("3 tell people", "drafted for the friends' chat (practice: NOT actually sent): \"FRIDAY is answering again "
                  "(on a backup model, so it may be plainer). Cause still being checked. Next update in 15 minutes.\"")
        before = (load.sent, load.failed)
        time.sleep(6)
        notes.add("verify", f"live traffic during 6 s on the backup: {load.sent - before[0]} questions, {load.failed - before[1]} failed", "after_switch")
        after = ops(["status"], env)
        notes.add("4 notes", "ops status after the switch:\n" + after)
        open(os.path.join(args.evidence, "ops-status-after-switch.txt"), "w", encoding="utf-8").write(after + "\n")
        open(os.path.join(args.evidence, "dashboard-after-switch.html"), "w", encoding="utf-8").write(get(base + "/dashboard"))

        # ---- step 5: find the cause from `ops status`' "why they failed" lines, fix it, switch back ---------------
        why = [ln.strip() for ln in after.splitlines() if "why they failed" in ln]
        notes.add("5 diagnose", "read from ops status: " + (" / ".join(why) or "nothing"))
        if not any("down:" in ln for ln in why):
            notes.add("BLOCKED", "ops status did not show a down: failure; the cause could not be read from it")
            load.stop()
            return 1
        notes.add("5 cause", "'down: ... HTTP 503' from the primary on every failed question: the primary model is down "
                  "(here, the pretend primary we set to 'down' on purpose)")
        notes.add("5 fix", ops(["fault", "primary", "ok"], env), "fixed")
        notes.add("5 fix", ops(["switch", "primary"], env), "back_to_primary")
        notes.add("verify", "ops probe after switching back:\n" + ops(["probe", "--url", base], env))
        before = (load.sent, load.failed)
        time.sleep(6)
        notes.add("verify", f"live traffic during 6 s back on the primary: {load.sent - before[0]} questions, {load.failed - before[1]} failed", "end")
        notes.add("6 next day", "postmortem to be written from these notes: postmortems/practice.md")
        load.stop()
        final = ops(["status"], env)
        notes.add("verify", "ops status at the end:\n" + final)
        open(os.path.join(args.evidence, "ops-status-final.txt"), "w", encoding="utf-8").write(final + "\n")
        time.sleep(4)                                    # one more checker pass, so the state is current
        open(os.path.join(args.evidence, "dashboard-final.html"), "w", encoding="utf-8").write(get(base + "/dashboard"))
        open(os.path.join(args.evidence, "summary-final.json"), "w", encoding="utf-8").write(json.dumps(json.loads(get(base + "/api/summary")), indent=2))
    finally:
        if "load" in locals():
            load.stop()
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
        server_log.close()

    # ---- the evidence, worked out from the real rows ---------------------------------------------------------------
    rows = MetricsStore(os.path.join(data, "metrics.jsonl")).read()
    t = notes.marks
    floor = {k: int(v) for k, v in t.items()}          # rows are stamped in whole seconds, so compare in whole seconds
    page_at = calendar.timegm(time.strptime(page.split()[1], "%Y-%m-%dT%H:%M:%SZ"))
    errors = [r for r in rows if r["status"] == "error"]    # the model failing: what the outage did
    others = [r for r in rows if r["status"] not in ("ok", "error")]
    summary = {
        "questions_total": len(rows), "failed_total": len(errors) + len(others),
        "failed_by_status": {s_: sum(1 for r in rows if r["status"] == s_) for s_ in sorted({r["status"] for r in rows}) if s_ != "ok"},
        "baseline_failed_rows_before_the_break": sum(1 for r in rows if r["status"] != "ok" and r["time"] < floor["break"]),
        "break_at": iso(t["break"]), "page_written_at": iso(page_at), "switch_at": iso(t["switch"]), "recovered_at": iso(t["recovered"]),
        "seconds_break_to_page": page_at - int(t["break"]),
        "seconds_page_to_switch": int(t["switch"]) - page_at,
        "seconds_break_to_switch": int(t["switch"]) - int(t["break"]),
        "seconds_break_to_recovered_probe": round(t["recovered"] - t["break"], 1),
        "outage_errors_total": len(errors),
        "outage_errors_before_the_page": sum(1 for r in errors if r["time"] <= page_at),
        "outage_errors_between_page_and_switch": sum(1 for r in errors if page_at < r["time"] <= floor["switch"]),
        "outage_errors_after_switch": sum(1 for r in errors if r["time"] > floor["switch"]),
        "first_outage_error_at": iso(min(r["time"] for r in errors)) if errors else None,
        "last_outage_error_at": iso(max(r["time"] for r in errors)) if errors else None,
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
