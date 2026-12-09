"""The dashboard: ONE self-contained HTML page (inline CSS and SVG, no scripts, no fonts or files to load) that
says whether FRIDAY is OK for real people, measured against the SLO, from the metrics file.

    python -m friday.dashboard                 write dashboard.html from data/metrics.jsonl
    python -m friday.dashboard --out docs/x.html --metrics path/to/metrics.jsonl

The running server serves the same page live at GET /dashboard (it refreshes itself every 30 seconds).
"""
import argparse
import html
import os
import time
from datetime import datetime, timezone

from friday import signals, switch
from friday.settings import Settings
from friday.store import MetricsStore

HEADLINE = {
    "ok": ("FRIDAY is OK", "Questions are getting working answers, within the promise."),
    "careful": ("FRIDAY is OK, but watch it", ""),
    "recovering": ("FRIDAY is recovering", ""),
    "down": ("FRIDAY is NOT OK", ""),
    "nodata": ("No questions yet", "Nothing has been asked in the last 24 hours, so there is nothing to judge."),
}
CSS = """
:root{--bg:#f6f7f9;--card:#fff;--ink:#16202a;--mute:#5b6773;--line:#e2e6ea;--ok:#1a7f4b;--okbg:#e6f4ec;--warn:#9a5b00;
--warnbg:#fff1d6;--bad:#b3261e;--badbg:#fde7e5;--idle:#44505c;--idlebg:#e8ecf0;--bar:#3b6ea5;--barbad:#b3261e}
@media(prefers-color-scheme:dark){:root{--bg:#0f1419;--card:#171d24;--ink:#e8edf2;--mute:#9aa6b2;--line:#2a333d;--ok:#5fd199;
--okbg:#12301f;--warn:#f0b34a;--warnbg:#3a2a0a;--bad:#ff8a80;--badbg:#3d1512;--idle:#b4bec8;--idlebg:#222b34;--bar:#6aa5e0;--barbad:#ff8a80}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.45 system-ui,Segoe UI,Roboto,sans-serif}
main{max-width:980px;margin:0 auto;padding:24px 16px 48px}
.banner{border-radius:14px;padding:20px 24px;margin-bottom:20px;border:1px solid var(--line)}
.banner h1{margin:0 0 4px;font-size:1.7rem}.banner p{margin:0;font-size:1.05rem}
.s-ok{background:var(--okbg);color:var(--ok)}.s-recovering,.s-careful{background:var(--warnbg);color:var(--warn)}
.s-down{background:var(--badbg);color:var(--bad)}.s-nodata{background:var(--idlebg);color:var(--idle)}
.banner p,.banner h1{color:var(--ink)}.banner .tag{font-weight:700;letter-spacing:.04em;font-size:.8rem}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:14px;margin-bottom:20px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px}
.card h2{margin:0 0 2px;font-size:.8rem;text-transform:uppercase;letter-spacing:.06em;color:var(--mute)}
.big{font-size:2rem;font-weight:700;line-height:1.2}.sub{color:var(--mute);font-size:.88rem}
.meter{height:10px;border-radius:6px;background:var(--idlebg);overflow:hidden;margin:10px 0 6px}
.meter>span{display:block;height:100%;background:var(--ok)}.meter.warn>span{background:var(--warn)}.meter.bad>span{background:var(--bad)}
section{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px 18px;margin-bottom:20px}
section h2{margin:0 0 8px;font-size:1.05rem}table{border-collapse:collapse;width:100%;font-size:.92rem}
td,th{text-align:left;padding:5px 8px;border-bottom:1px solid var(--line)}th{color:var(--mute);font-weight:600}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}
svg text{fill:var(--mute);font-size:10px}.alert-line{font:12px/1.4 ui-monospace,Consolas,monospace;margin:3px 0;word-break:break-word}
footer{color:var(--mute);font-size:.82rem}code{font-family:ui-monospace,Consolas,monospace;font-size:.9em}
"""


def _e(x):
    return html.escape(str(x))


def _iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _secs(ms):
    """A speed people can read: 44 ms, 1.20 s."""
    return f"{ms:.0f} ms" if ms < 1000 else f"{ms / 1000:.2f} s"


def _pct(x, digits=1):
    return f"{x * 100:.{digits}f}%"


def _chart(hourly):
    w, h, pad = 900, 150, 22
    top = max([1] + [b["total"] for b in hourly])
    bw = (w - 2 * pad) / len(hourly)
    parts = [f'<svg viewBox="0 0 {w} {h + 22}" role="img" aria-label="Questions per hour for the last 24 hours, failed ones in red" width="100%">']
    for i, b in enumerate(hourly):
        x = pad + i * bw
        ok_h = (b["total"] - b["errors"]) / top * h
        bad_h = b["errors"] / top * h
        parts.append(f'<rect x="{x + 1:.1f}" y="{h - ok_h - bad_h:.1f}" width="{bw - 2:.1f}" height="{bad_h:.1f}" fill="var(--barbad)"><title>{_e(_iso(b["end"]))}: {b["errors"]} failed of {b["total"]}</title></rect>')
        parts.append(f'<rect x="{x + 1:.1f}" y="{h - ok_h:.1f}" width="{bw - 2:.1f}" height="{ok_h:.1f}" fill="var(--bar)"><title>{_e(_iso(b["end"]))}: {b["total"] - b["errors"]} answered of {b["total"]}</title></rect>')
    for i in (0, 6, 12, 18, 23):
        parts.append(f'<text x="{pad + i * bw:.0f}" y="{h + 14}">{_e(datetime.fromtimestamp(hourly[i]["end"], timezone.utc).strftime("%H:%M"))}</text>')
    parts.append(f'<text x="2" y="10">{top}</text><line x1="{pad}" x2="{w - pad}" y1="{h}" y2="{h}" stroke="var(--line)"/></svg>')
    return "".join(parts)


def _alert_lines(path, n=6):
    try:
        with open(path, encoding="utf-8") as f:
            lines = [ln.rstrip().replace("**", "") for ln in f if ln.startswith("- ")]
    except OSError:
        return []
    return lines[-n:]


def render(summary, settings, active_model="primary", alert_lines=()):
    s, b = summary, summary["budget"]
    title, line = HEADLINE[s["state"]]
    if s["reasons"]:
        line = "; ".join(s["reasons"]).capitalize() + "."
    meter_cls = "bad" if b["remaining_share"] <= 0 else ("warn" if b["remaining_share"] <= 0.25 else "")
    left = max(0.0, min(1.0, b["remaining_share"]))
    p95 = s["latency"]["p95_ms_1h"]
    cap = s["capacity"]
    e = s["errors"]
    status_rows = "".join(f"<tr><td>{_e(k)}</td><td class='n'>{v}</td></tr>" for k, v in sorted(e["by_status_7d"].items()))
    alerts_html = "".join(f"<div class='alert-line'>{_e(a)}</div>" for a in alert_lines) or "<div class='sub'>No alerts written.</div>"
    good = "no questions yet" if b["good_share"] is None else f"{_pct(b['good_share'], 2)} of questions got a working answer"
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="refresh" content="30"><title>FRIDAY: is it OK?</title><style>{CSS}</style></head><body><main>
<div class="banner s-{_e(s['state'])}" role="status"><div class="tag">{_e(s['state'].upper())}</div>
<h1>{_e(title)}</h1><p>{_e(line)}</p></div>

<div class="grid">
<div class="card"><h2>Traffic</h2><div class="big">{s['traffic']['per_hour']}</div><div class="sub">questions in the last hour<br>{s['traffic']['last_24h']} in 24 h, {s['traffic']['last_7d']} in {b['days']} days</div></div>
<div class="card"><h2>Latency (p95)</h2><div class="big">{'n/a' if p95 is None else _secs(p95)}</div><div class="sub">19 in 20 answers were faster, last hour{'' if p95 is None else f'<br>median {_secs(s["latency"]["p50_ms_1h"])}'}<br>warn above {s['latency']['warn_ms'] / 1000:g} s</div></div>
<div class="card"><h2>Errors</h2><div class="big">{_pct(e['rate_1h'])}</div><div class="sub">failed in the last hour<br>{_pct(e['rate_5m'])} in the last 5 min ({e['total_5m']} questions)<br>{_pct(e['rate_7d'], 2)} over {b['days']} days</div></div>
<div class="card"><h2>Capacity</h2><div class="big">{_pct(cap['used_share'], 0)}</div><div class="sub">of today's free-model limit<br>{cap['calls_today']} of {cap['daily_quota']} calls (UTC day)</div></div>
</div>

<section><h2>The promise: {_pct(b['slo'], 0)} of questions get a working answer, over {b['days']} days</h2>
<p style="margin:0 0 6px">Right now: <strong>{_e(good)}</strong>.</p>
<div class="meter {meter_cls}" role="img" aria-label="Error budget left: {_pct(left, 0)}"><span style="width:{left * 100:.1f}%"></span></div>
<div class="sub"><strong>{_pct(max(b['remaining_share'], 0), 0)} of the error budget is left</strong>
({max(b['answers_remaining'], 0):.1f} of {b['answers_allowed_bad']:.1f} allowed failed answers; {max(b['minutes_remaining'], 0):.0f} of {b['minutes_budget']:.1f} minutes of total outage).
Policy: <strong>{_e({'ship': 'ship as normal (over a quarter left)', 'careful': 'be careful: ship only small, safe changes', 'freeze': 'freeze features and fix reliability'}[b['policy']])}</strong>.</div></section>

<section><h2>Questions per hour, last 24 hours (red = failed)</h2>{_chart(s['hourly'])}</section>

<section><h2>Alerts</h2>
<div class="sub" style="margin-bottom:6px">Burn rule: 1 h at {s['alert']['burns']['1h']:.1f}×, 6 h at {s['alert']['burns']['6h']:.1f}×, 3 d at {s['alert']['burns']['3d']:.1f}× the allowed pace (page at 14.4× / 6×, ticket at 1×).
Streak rule: {s['alert']['streak']} bad hour(s) in a row (page at 3). Level now: <strong>{_e(s['alert']['level'].upper())}</strong>.</div>
{alerts_html}</section>

<section><h2>Failures by kind, last {b['days']} days</h2>
<table><tr><th>status</th><th class="n">questions</th></tr>{status_rows or '<tr><td colspan=2 class=sub>none</td></tr>'}</table>
<div class="sub" style="margin-top:6px">Online check (1 answer in 20): {e['eval_sampled_7d']} sampled, {e['eval_failed_7d']} failed.
Answering model right now: <strong>{_e(active_model)}</strong>.</div></section>

<footer>Made from <code>{_e(os.path.basename(settings.metrics_path))}</code> at {_e(_iso(s['now']))}. Retention: {settings.retention_days} days.
Only times, statuses, speeds and a scrambled id are stored: never the question, the answer or the person. See OPS.md and RUNBOOK.md.</footer>
</main></body></html>"""


def build(settings=None, now=None):
    settings = settings or Settings.from_env()
    now = time.time() if now is None else now
    rows = MetricsStore(settings.metrics_path).read()
    summary = signals.summarize(rows, now, settings)
    return render(summary, settings, switch.get_active(settings.switch_path), _alert_lines(settings.alerts_path))


def main(argv=None):
    ap = argparse.ArgumentParser(description="Write FRIDAY's dashboard as one HTML file.")
    ap.add_argument("--out", default="dashboard.html")
    ap.add_argument("--metrics", default="")
    ap.add_argument("--alerts", default="")
    args = ap.parse_args(argv)
    settings = Settings.from_env()
    if args.metrics:
        settings.data_dir = os.path.dirname(args.metrics) or "."
    if args.alerts:
        settings.alerts_path = args.alerts
    page = build(settings)
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(page)
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
