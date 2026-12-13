"""One command: re-run every ready agent, compare with its previous run, rebuild the report.

  python -m pg.run_all                                   # every ready agent, default model
  python -m pg.run_all --models claude-sonnet-5-5,claude-haiku-5-5   # model comparison
  python -m pg.run_all --agents fake

"Ready" = the agent's bulletin status is READY FOR EVAL or later. Agents with no bulletin (the fake) always run.
"""
import argparse
import json

from . import db, diff, report
from .run import ROOT, run_agent

READY = {"READY FOR EVAL", "IN EVAL", "PASSED", "FIX NEEDED", "HANDED OFF"}


def is_ready(cfg) -> bool:
    b = cfg.get("bulletin")
    if not b:
        return True
    path = ROOT.parent / "shared" / "bulletin" / f"{b}.md"
    if not path.exists():
        return False
    first = path.read_text(encoding="utf-8").splitlines()[0]
    return first.replace("STATUS:", "").strip() in READY


def _suite_label(cfg, size):
    """Same label run_agent records, so quick runs are only compared with quick runs."""
    from .run import read_suite, quick_ids
    h, _ = read_suite(ROOT / cfg["suite"])
    base = f"{h.get('suite')}-{h.get('version', '?')}"
    return base + "-quick" if size == "quick" and quick_ids(cfg) is not None else base


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--agents", help="comma list; default = every ready agent in agents.json")
    ap.add_argument("--models", help="comma list of agent models to compare (sets MHP_MODEL_DEFAULT per run)")
    ap.add_argument("--full", action="store_true", help="whole test sets (final scorecards); default is quick samples")
    args = ap.parse_args()
    size = "full" if args.full else "quick"
    registry = json.loads((ROOT / "agents.json").read_text(encoding="utf-8"))
    names = args.agents.split(",") if args.agents else [n for n, c in registry.items() if is_ready(c)]
    skipped = [n for n in registry if n not in names]
    con = db.connect()
    summary = []
    for name in names:
        prev = diff.latest_two(con, name, _suite_label(registry[name], size))
        baseline = prev[-1] if prev else None
        if args.models:
            ids = []
            for m in args.models.split(","):
                rid, _ = run_agent(name, variant=f"model={m}", extra_env={"MHP_MODEL_DEFAULT": m}, size=size)
                ids.append(rid)
            summary.append("MODEL COMPARISON")
            for x, y in zip(ids, ids[1:]):
                summary += diff.diff(con, x, y)
        else:
            rid, _ = run_agent(name, size=size)
            if baseline:
                summary += diff.diff(con, baseline, rid)
            else:
                summary.append(f"{name}: first run {rid}, nothing to compare yet")
    path = report.build()
    print("\n=== What changed")
    print("\n".join(summary) or "nothing ran")
    if skipped:
        print("not ready (skipped): " + ", ".join(skipped))
    print(f"report: {path}")


if __name__ == "__main__":
    main()
