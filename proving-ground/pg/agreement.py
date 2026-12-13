"""Gold set: export a CSV for Alex to label, then score judge-vs-Alex agreement.

  python -m pg.agreement export --run 2026-12-09-04 --metric faithfulness [--n 40]
  python -m pg.agreement score  --csv gold/<file>.csv

Alex labels blind: the CSV never shows the judge's verdict (avoids anchoring).
Protocol: gold/PROTOCOL.md.
"""
import argparse
import csv
import json
import random
import sys
from datetime import datetime
from pathlib import Path

from . import db, scoring, stats

ROOT = Path(__file__).resolve().parent.parent
GOLD = ROOT / "gold"
TARGET = 0.85  # ACCEPTANCE.md: judge agrees with Alex on >= 85%

AGREEMENT_SCHEMA = """CREATE TABLE IF NOT EXISTS agreement (
  scored_at TEXT, csv_file TEXT, run_id TEXT, metric TEXT, n INTEGER, agree INTEGER,
  raw REAL, kappa REAL, ci_low REAL, ci_high REAL, verdict TEXT);"""


def raw_and_kappa(human, judged):
    """Raw agreement and Cohen's kappa for two equal-length lists of 0/1 labels."""
    n = len(human)
    if n == 0:
        return 0.0, 0.0
    po = sum(1 for a, b in zip(human, judged) if a == b) / n
    p_h, p_j = sum(human) / n, sum(judged) / n
    pe = p_h * p_j + (1 - p_h) * (1 - p_j)
    kappa = 1.0 if pe == 1 else (po - pe) / (1 - pe)
    return po, kappa


def _show(inp):
    return inp["question"] if set(inp) == {"question"} else json.dumps(inp, ensure_ascii=False)


def export(run_id, metric, n, seed=7):
    con = db.connect()
    agent = con.execute("SELECT agent_name FROM runs WHERE run_id=?", (run_id,)).fetchone()
    if not agent:
        sys.exit(f"no run {run_id}")
    cfg = json.loads((ROOT / "agents.json").read_text(encoding="utf-8"))[agent[0]]
    sections = scoring.load_sections(ROOT / cfg["docs"])
    cases = {c["case_id"]: c for c in (json.loads(l) for l in (ROOT / cfg["suite"]).read_text(encoding="utf-8").splitlines()
                                       if l.strip()) if "case_id" in c}
    rows = con.execute("SELECT case_id, raw_output FROM cases WHERE run_id=? AND raw_output IS NOT NULL", (run_id,)).fetchall()
    applies = next((jm.get("applies_when") for jm in cfg.get("judge_metrics", []) if jm["metric"] == metric), None)
    if applies:
        rows = [r for r in rows if cases.get(r[0], {}).get("gold", {}).get(applies)]
    rng = random.Random(seed)
    rng.shuffle(rows)
    # stratify: round-robin over tags so edge/adversarial cases are not crowded out
    by_tag = {}
    for cid, raw in rows:
        tag = (cases.get(cid, {}).get("tags") or ["normal"])[0]
        by_tag.setdefault(tag, []).append((cid, raw))
    picked = []
    while len(picked) < n and any(by_tag.values()):
        for tag in sorted(by_tag):
            if by_tag[tag] and len(picked) < n:
                picked.append(by_tag[tag].pop())
    GOLD.mkdir(exist_ok=True)
    path = GOLD / f"{agent[0]}-{metric}-{run_id}.csv"
    with open(path, "w", newline="", encoding="utf-8-sig") as f:  # -sig so Excel shows § and – correctly
        w = csv.writer(f)
        w.writerow(["item_id", "run_id", "case_id", "metric", "question", "agent_answer", "cited_evidence",
                    "alex_label (PASS or FAIL)", "alex_note"])
        for i, (cid, raw) in enumerate(picked, 1):
            o = json.loads(raw)
            ev = " | ".join(f"{c.get('section')}: {sections.get(c.get('section'), '(not found)')}"
                            for c in (o.get("citations") or []))
            w.writerow([f"G-{i:03d}", run_id, cid, metric, _show(cases[cid]["input"]),
                        o.get("answer", ""), ev or "(no citation)", "", ""])
    print(f"wrote {len(picked)} items: {path}")


def score(csv_path):
    con = db.connect()
    con.executescript(AGREEMENT_SCHEMA)
    human, judged, misses, run_id, metric = [], [], [], None, None
    with open(csv_path, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            label = (r.get("alex_label (PASS or FAIL)") or "").strip().upper()
            if label not in ("PASS", "FAIL"):
                continue
            run_id, metric = r["run_id"], r["metric"]
            j = con.execute("SELECT value FROM scores WHERE run_id=? AND case_id=? AND metric_name=?",
                            (run_id, r["case_id"], metric)).fetchone()
            if j is None:
                continue  # judge has not scored this item (e.g. judge shelved)
            h, jv = (1 if label == "PASS" else 0), (1 if j[0] >= 1.0 else 0)
            human.append(h)
            judged.append(jv)
            if h != jv:
                misses.append(r["item_id"])
    n = len(human)
    if n == 0:
        print("no items with both an Alex label and a judge score yet")
        return
    raw, kappa = raw_and_kappa(human, judged)
    agree = sum(1 for a, b in zip(human, judged) if a == b)
    lo, hi = stats.wilson(agree, n)
    v = stats.verdict(agree, n, TARGET)
    con.execute("INSERT INTO agreement VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (datetime.now().isoformat(timespec="seconds"), str(csv_path), run_id, metric, n, agree, raw, kappa, lo, hi, v))
    con.commit()
    print(f"judge vs Alex on {metric}: {raw:.1%} ({agree}/{n}), kappa {kappa:.2f}, 95% interval {lo:.0%}-{hi:.0%} -> {v}")
    if misses:
        print("disagreements: " + ", ".join(misses))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export")
    e.add_argument("--run", required=True)
    e.add_argument("--metric", required=True)
    e.add_argument("--n", type=int, default=40)
    s = sub.add_parser("score")
    s.add_argument("--csv", required=True)
    a = ap.parse_args()
    export(a.run, a.metric, a.n) if a.cmd == "export" else score(a.csv)


if __name__ == "__main__":
    main()
