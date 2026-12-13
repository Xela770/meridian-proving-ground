"""Compare two runs gate by gate.   python -m pg.diff --agent fake   (latest vs. previous ok run)
                                   python -m pg.diff --a <run_id> --b <run_id>
A gate that moves more than 2 points is flagged REGRESSION or IMPROVEMENT (ACCEPTANCE.md repeatability band)."""
import argparse
import sys

from . import db

DELTA = 0.02


def latest_two(con, agent, suite=None):
    q = "SELECT run_id FROM runs WHERE agent_name=? AND status='ok'" + (" AND suite_version=?" if suite else "")
    rows = con.execute(q + " ORDER BY created_at DESC, run_id DESC LIMIT 2", (agent, suite) if suite else (agent,)).fetchall()
    return [r[0] for r in rows][::-1]


def diff(con, a, b) -> list:
    ra = con.execute("SELECT agent_name, suite_version, agent_model, prompt_variant, total_cost, duration_seconds FROM runs WHERE run_id=?", (a,)).fetchone()
    rb = con.execute("SELECT agent_name, suite_version, agent_model, prompt_variant, total_cost, duration_seconds FROM runs WHERE run_id=?", (b,)).fetchone()
    out = [f"{ra[0]}: {a} ({ra[2]}, {ra[3]}) -> {b} ({rb[2]}, {rb[3]})"]
    if ra[1] != rb[1]:
        out.append(f"  NOTE: different suites ({ra[1]} vs {rb[1]}); numbers are not directly comparable")
    ga = {r[0]: r[1:] for r in con.execute("SELECT gate_name, result_value, verdict FROM gates WHERE run_id=?", (a,))}
    gb = {r[0]: r[1:] for r in con.execute("SELECT gate_name, result_value, verdict FROM gates WHERE run_id=?", (b,))}
    for name in gb:
        (va, verda), (vb, verdb) = ga.get(name, (None, "-")), gb[name]
        if va is None or vb is None:
            flag = "" if verda == verdb else "CHANGED"
            out.append(f"  {flag:<11} {name}: {verda} -> {verdb}")
            continue
        d = vb - va
        flag = "REGRESSION" if d < -DELTA else "IMPROVEMENT" if d > DELTA else ("CHANGED" if verda != verdb else "same")
        out.append(f"  {flag:<11} {name}: {va:.1%} -> {vb:.1%} ({d * 100:+.1f} pts) [{verda} -> {verdb}]")
    out.append(f"  cost ${ra[4]:.4f} -> ${rb[4]:.4f} ({rb[4] - ra[4]:+.4f}) | duration {ra[5]:.1f}s -> {rb[5]:.1f}s")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--agent")
    ap.add_argument("--a")
    ap.add_argument("--b")
    args = ap.parse_args()
    con = db.connect()
    if args.a and args.b:
        a, b = args.a, args.b
    else:
        pair = latest_two(con, args.agent)
        if len(pair) < 2:
            sys.exit("need two completed runs to compare")
        a, b = pair
    print("\n".join(diff(con, a, b)))


if __name__ == "__main__":
    main()
