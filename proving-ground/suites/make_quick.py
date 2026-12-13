"""Pick the fixed quick-check samples (routine runs). Same cases every run, so quick runs compare with each other.

Stratified by case type (the most specific tag), at least one case from every type that fits, fixed seed.
Concierge has no quick sample: its whole set costs about $0.20 on Haiku.
Run: .venv/Scripts/python.exe suites/make_quick.py  -> suites/<agent>/quick_v1.txt
"""
import json, math, random, pathlib
from collections import defaultdict

HERE = pathlib.Path(__file__).parent
SIZES = {"scout": 8, "archive": 40, "ledger": 30}

for agent, n in SIZES.items():
    rows = [json.loads(l) for l in (HERE / agent / "v1.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    cases = [r for r in rows if "case_id" in r]
    groups = defaultdict(list)
    for c in cases:
        groups[c["tags"][-1]].append(c["case_id"])
    rng = random.Random(f"quick-{agent}-v1")
    # proportional share, at least one per type, trimmed largest-first to hit n exactly
    share = {g: max(1, round(n * len(ids) / len(cases))) for g, ids in groups.items()}
    while sum(share.values()) > n:
        share[max(share, key=lambda g: (share[g], g))] -= 1
    while sum(share.values()) < n:
        share[max(groups, key=lambda g: (len(groups[g]) - share[g], g))] += 1
    picked = sorted(cid for g, ids in sorted(groups.items()) for cid in rng.sample(sorted(ids), min(share[g], len(ids))))
    lines = [f"# quick sample v1 for {agent}: {len(picked)} of {len(cases)} cases, by type: "
             + ", ".join(f"{g} {share[g]}" for g in sorted(share))] + picked
    (HERE / agent / "quick_v1.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(lines[0])
