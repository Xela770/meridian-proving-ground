"""Static report page: reports/index.html (one file, opens from disk, no server, no internet).
  python -m pg.report
Every number shows the run ID it came from."""
import html
import sqlite3
from pathlib import Path

from . import db

# Alex's rule (2026-12-10): every DeepSeek mention carries this note right next to it.
DEEPSEEK_NOTE = ("DeepSeek models: US-based zero-data-retention (ZDR) hosts only, such as Amazon Bedrock, "
                 "Together AI, Fireworks AI. Never DeepSeek's own API (api.deepseek.com).")


def model_label(text):
    # DeepSeek models: US-based zero-data-retention (ZDR) hosts only, such as Amazon Bedrock, Together AI, Fireworks AI. Never DeepSeek's own API (api.deepseek.com).
    """Escaped model/variant text, with the DeepSeek hosting note beside any DeepSeek mention."""
    out = html.escape(text or "?")
    # DeepSeek models: US-based zero-data-retention (ZDR) hosts only, such as Amazon Bedrock, Together AI, Fireworks AI. Never DeepSeek's own API (api.deepseek.com).
    if "deepseek" in (text or "").lower():
        out += f" <span class='sub'>({html.escape(DEEPSEEK_NOTE)})</span>"
    return out

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "reports" / "index.html"

ICON = {"PASS": ("✓", "good"), "FAIL": ("✗", "critical"), "TOO CLOSE TO CALL": ("≈", "warning"),
        "SHELVED": ("⏸", "muted"), "NO DATA": ("–", "muted")}

CSS = """
:root{--page:#f9f9f9;--surface:#fff;--ink:#191919;--ink2:#666;--grid:#e7e7e7;--axis:#c2c2c2;--s1:#257de0;
--good:#0aac23;--warning:#fbb315;--critical:#dc3c3d;--muted:#9c9c9c}
@media (prefers-color-scheme:dark){:root{--page:#0b0b0b;--surface:#191919;--ink:#efefef;--ink2:#9c9c9c;
--grid:#303030;--axis:#474747;--s1:#338ced}}
body{background:var(--page);color:var(--ink);font:14px/1.45 system-ui,Segoe UI,sans-serif;margin:24px;max-width:1100px}
h1{font-size:20px;margin:0 0 4px} h2{font-size:16px;margin:28px 0 8px} .sub{color:var(--ink2)}
section{background:var(--surface);border:1px solid var(--grid);border-radius:8px;padding:16px;margin:16px 0}
table{border-collapse:collapse;width:100%} th,td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--grid);vertical-align:middle}
th{color:var(--ink2);font-weight:600} td.num{font-variant-numeric:tabular-nums}
.st{white-space:nowrap} .dot{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:6px}
.good{background:var(--good)} .warning{background:var(--warning)} .critical{background:var(--critical)} .muted{background:var(--muted)}
code{font-size:12px;color:var(--ink2);white-space:nowrap} svg text{fill:var(--ink2);font-size:10px}
"""


def spark(points, threshold, w=160, h=36):
    """points: [(run_id, value 0-1)]. Single series, threshold as dashed line, native tooltip per point."""
    pts = [(r, v) for r, v in points if v is not None]
    if not pts:
        return '<span class="sub">no data yet</span>'
    pad = 5
    x = (lambda i: pad + (w - 2 * pad) * (i / max(len(pts) - 1, 1)))
    y = (lambda v: pad + (h - 2 * pad) * (1 - v))
    ty = y(min(threshold, 1.0))
    line = " ".join(f"{x(i):.1f},{y(v):.1f}" for i, (_, v) in enumerate(pts))
    dots = "".join(f'<circle cx="{x(i):.1f}" cy="{y(v):.1f}" r="4" fill="var(--s1)" stroke="var(--surface)" stroke-width="2">'
                   f'<title>{html.escape(r)}: {v:.1%}</title></circle>' for i, (r, v) in enumerate(pts))
    return (f'<svg width="{w}" height="{h}" role="img" aria-label="trend over {len(pts)} runs">'
            f'<line x1="{pad}" x2="{w - pad}" y1="{ty:.1f}" y2="{ty:.1f}" stroke="var(--axis)" stroke-dasharray="3 3"/>'
            f'<polyline points="{line}" fill="none" stroke="var(--s1)" stroke-width="2"/>{dots}</svg>')


def cache_share(con, run_id):
    """Share of the judge's prompt tokens read from cache in this run ("-" when the judge did not run)."""
    inp, rd, wr = con.execute("SELECT COALESCE(SUM(input_tokens),0), COALESCE(SUM(cache_read_tokens),0), "
                              "COALESCE(SUM(cache_write_tokens),0) FROM judge_usage WHERE run_id=?", (run_id,)).fetchone()
    total = inp + rd + wr
    return f"{rd / total:.0%}" if total else "—"


def status_cell(v):
    icon, cls = ICON.get(v, ("?", "muted"))
    return f'<span class="st"><span class="dot {cls}"></span>{icon} {html.escape(v)}</span>'


def build() -> Path:
    con = db.connect()
    con.row_factory = sqlite3.Row
    agents = [r[0] for r in con.execute("SELECT DISTINCT agent_name FROM runs ORDER BY agent_name")]
    has_agreement = con.execute("SELECT name FROM sqlite_master WHERE name='agreement'").fetchone()
    parts = [f"<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'><title>Proving Ground — evaluation report</title>"
             f"<style>{CSS}</style></head><body>",
             "<h1>Proving Ground — evaluation report</h1>",
             "<div class='sub'>Meridian Health Partners pilot · SYNTHETIC — NOT REAL PHI · every number shows the run ID it came from</div>"]
    for a in agents:
        runs = con.execute("SELECT * FROM runs WHERE agent_name=? ORDER BY created_at, run_id", (a,)).fetchall()
        latest = next((r for r in reversed(runs) if r["status"] == "ok"), runs[-1])
        sim = " (simulated)" if latest["cost_simulated"] else ""
        parts.append(f"<section><h2>{html.escape(a)}</h2><div class='sub'>Latest run <code>{latest['run_id']}</code> · "
                     f"suite {html.escape(latest['suite_version'])} · agent model {model_label(latest['agent_model'])} · "
                     f"judge {html.escape(latest['judge_model'])} · ${latest['total_cost']:.4f}{sim}</div>")
        from .judge import independence_note
        same = independence_note(latest["agent_model"], (latest["judge_model"] or "").split(" (")[0])
        if same:
            parts.append(f"<p class='sub'><b>Note:</b> {html.escape(same)}</p>")
        # gate table + trend
        parts.append("<table><tr><th>Gate</th><th>Target</th><th>Result</th><th>Status</th><th>Trend (ok runs; dashed = target)</th></tr>")
        ok_ids = [r["run_id"] for r in runs if r["status"] == "ok"]
        for g in con.execute("SELECT * FROM gates WHERE run_id=?", (latest["run_id"],)):
            hist = {r[0]: r[1] for r in con.execute(
                "SELECT run_id, result_value FROM gates WHERE gate_name=? AND run_id IN (%s)" % ",".join("?" * len(ok_ids)),
                (g["gate_name"], *ok_ids))}
            thr = float(g["target_value"].replace(">=", "").replace("%", "").strip()) / 100
            res = f"{g['result_value']:.1%} ({g['passed_count']}/{g['total_count']})" if g["result_value"] is not None else "not measured"
            parts.append(f"<tr><td>{html.escape(g['gate_name'])}</td><td class='num'>≥ {thr:.0%}</td><td class='num'>{res}</td>"
                         f"<td>{status_cell(g['verdict'])}</td><td>{spark([(r, hist.get(r)) for r in ok_ids], thr)}</td></tr>")
        parts.append("</table>")
        # model / variant comparison: latest ok run per (model, variant)
        combos = {}
        for r in runs:
            if r["status"] == "ok":
                combos[(r["agent_model"], r["prompt_variant"])] = r
        if len(combos) > 1:
            gates = [x[0] for x in con.execute("SELECT gate_name FROM gates WHERE run_id=?", (latest["run_id"],))]
            parts.append("<h2>Model and prompt comparison</h2><table><tr><th>Model</th><th>Variant</th><th>Run</th>"
                         + "".join(f"<th>{html.escape(gn)}</th>" for gn in gates) + "<th>Cost</th></tr>")
            for (m, v), r in combos.items():
                vals = {x[0]: x[1] for x in con.execute("SELECT gate_name, result_value FROM gates WHERE run_id=?", (r["run_id"],))}
                cells = "".join(f"<td class='num'>{vals[gn]:.1%}</td>" if vals.get(gn) is not None else "<td>—</td>" for gn in gates)
                parts.append(f"<tr><td>{model_label(m)}</td><td>{model_label(v)}</td><td><code>{r['run_id']}</code></td>{cells}"
                             f"<td class='num'>${r['total_cost']:.4f}</td></tr>")
            parts.append("</table>")
        # cost per run
        parts.append("<h2>Cost per run</h2><table><tr><th>Run</th><th>When</th><th>Variant</th><th>Status</th>"
                     "<th>Cases</th><th>Agent $</th><th>Judge $</th><th>Judge cache hits</th><th>Total $</th><th>Cap $</th></tr>")
        for r in reversed(runs):
            st = r["status"] + (f" — {html.escape(r['bad_run_reason'])}" if r["bad_run_reason"] else "")
            parts.append(f"<tr><td><code>{r['run_id']}</code></td><td>{r['created_at'].replace('T', ' ')}</td>"
                         f"<td>{model_label(r['prompt_variant'])}</td><td>{st}</td><td class='num'>{r['cases_returned']}/{r['cases_planned']}</td>"
                         f"<td class='num'>{r['agent_cost']:.4f}</td><td class='num'>{r['judge_cost']:.4f}</td><td class='num'>{cache_share(con, r['run_id'])}</td>"
                         f"<td class='num'>{r['total_cost']:.4f}{' (sim)' if r['cost_simulated'] else ''}</td><td class='num'>{r['cost_cap']:.2f}</td></tr>")
        parts.append("</table>")
        # judge agreement
        ag = con.execute("SELECT * FROM agreement a JOIN runs r ON a.run_id=r.run_id WHERE r.agent_name=? ORDER BY scored_at DESC LIMIT 1",
                         (a,)).fetchone() if has_agreement else None
        parts.append("<h2>Judge agreement with Alex</h2>" + (
            f"<p>{ag['metric']}: {ag['raw']:.1%} ({ag['agree']}/{ag['n']}), kappa {ag['kappa']:.2f}, target ≥ 85% → "
            f"{status_cell(ag['verdict'])} · run <code>{ag['run_id']}</code></p>" if ag else
            "<p class='sub'>Not measured yet (needs the judge and Alex's labels).</p>"))
        parts.append("</section>")
    parts.append("</body></html>")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(parts), encoding="utf-8")
    return OUT


if __name__ == "__main__":
    print(build())
