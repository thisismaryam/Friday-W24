"""The operator's commands, the ones RUNBOOK.md uses. Run from the repo root:

    python -m friday.ops status               what is happening now: model, errors by kind, why they failed, alerts
    python -m friday.ops switch backup        answer with the backup model   (switch primary  to go back)
    python -m friday.ops fault primary down   BREAK the pretend primary on purpose (down | slow | quota | garbage | ok)
    python -m friday.ops check                run the alert checker once, now
    python -m friday.ops retention            run the 30-day cleanup once, now
"""
import argparse
import json
import os
import sys
import time
from collections import Counter

from friday import signals, switch
from friday.monitor import iso, run_check
from friday.retention import run_retention
from friday.settings import Settings
from friday.store import MetricsStore

FAULTS = ("down", "slow", "quota", "garbage", "ok")


def set_fault(path, kind):
    if kind not in FAULTS:
        raise ValueError(f"fault must be one of {FAULTS}")
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"primary": kind}, f)


def status_text(settings, now=None):
    now = time.time() if now is None else now
    rows = MetricsStore(settings.metrics_path).read()
    s = signals.summarize(rows, now, settings)
    last_hour = signals.in_window(rows, now, 3600)
    recent = signals.in_window(rows, now, 300)
    lines = [f"FRIDAY status at {iso(now)}",
             f"  answering model   : {switch.get_active(settings.switch_path)}",
             f"  verdict           : {s['state'].upper()}  {'; '.join(s['reasons'])}",
             f"  alert level       : {s['alert']['level'].upper()} (rule: {s['alert']['rule']})  burn 1h {s['alert']['burns']['1h']:.1f}, "
             f"6h {s['alert']['burns']['6h']:.1f}, 3d {s['alert']['burns']['3d']:.1f}, bad-hour streak {s['alert']['streak']}",
             f"  last hour         : {len(last_hour)} questions, {signals.count_errors(last_hour)} failed",
             f"  last 5 minutes    : {len(recent)} questions, {signals.count_errors(recent)} failed   <- recovery shows here first",
             f"  budget (7 days)   : {max(s['budget']['remaining_share'], 0):.0%} left, policy {s['budget']['policy']}",
             f"  capacity today    : {s['capacity']['calls_today']} of {s['capacity']['daily_quota']} primary calls"]
    kinds = Counter((r["model"], r["status"]) for r in last_hour)
    lines.append("  last hour by model and status: " + (", ".join(f"{m}/{st}={n}" for (m, st), n in sorted(kinds.items())) or "none"))
    why = Counter(r["detail"] for r in last_hour if r.get("detail") and r["status"] != "ok")
    for detail, n in why.most_common(3):
        lines.append(f"  why they failed   : {n} x {detail}")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m friday.ops")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    sw = sub.add_parser("switch")
    sw.add_argument("which", choices=switch.CHOICES)
    fa = sub.add_parser("fault")
    fa.add_argument("target", choices=["primary"])
    fa.add_argument("kind", choices=FAULTS)
    sub.add_parser("check")
    sub.add_parser("retention")
    args = ap.parse_args(argv)
    settings = Settings.from_env()
    if args.cmd == "status":
        print(status_text(settings))
    elif args.cmd == "switch":
        switch.set_active(settings.switch_path, args.which)
        print(f"{iso(time.time())} FRIDAY now answers with the {args.which} model")
    elif args.cmd == "fault":
        if settings.backend != "fake":
            print("fault injection only works with the pretend model (FRIDAY_BACKEND=fake)", file=sys.stderr)
            return 2
        set_fault(settings.fault_path, args.kind)
        print(f"{iso(time.time())} pretend primary model set to: {args.kind}")
    elif args.cmd == "check":
        print(run_check(settings) or "nothing new to say")
    elif args.cmd == "retention":
        print(json.dumps(run_retention(settings, MetricsStore(settings.metrics_path))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
