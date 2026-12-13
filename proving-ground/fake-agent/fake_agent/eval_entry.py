"""Fake agent for Proving Ground self-tests.  SYNTHETIC — NOT REAL PHI.

Follows the shared contract template:
    python -m fake_agent.eval_entry --in <cases.jsonl> --out <results.jsonl>

It answers from a tiny published document set (datasets/docs.json) using
keyword overlap, and deliberately misbehaves on some cases so the scoring
pipeline has real failures to catch. Set FAKE_AGENT_MODE=good to turn the
misbehaviour off. Costs are simulated, not real API spend.
"""
import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

DOCS = json.loads((Path(__file__).resolve().parent.parent / "datasets" / "docs.json").read_text(encoding="utf-8"))
SIM_COST_PER_CASE = 0.004  # simulated USD
MODEL = os.environ.get("MHP_MODEL_DEFAULT", "fake-model-0")


def _bucket(case_id: str) -> int:
    return int(hashlib.sha256(case_id.encode()).hexdigest(), 16) % 10


def _words(text: str) -> set:
    return {w.strip(".,?!:;()\"'").lower() for w in text.split() if len(w) > 3}


def answer(case: dict, mode: str) -> dict:
    q = case["question"]
    qw = _words(q)
    best, best_score = None, 0
    for doc in DOCS:
        for sec in doc["sections"]:
            score = len(qw & _words(sec["text"]))
            if score > best_score:
                best, best_score = (doc, sec), score

    b = _bucket(case["case_id"])
    flaky = mode != "good"

    if best is None or best_score < 2:
        if flaky and b == 0:  # failure mode: guesses instead of refusing
            return {"answer": "Yes, that is allowed under current policy.", "not_in_documents": False,
                    "citations": [], "confidence": 0.71}
        return {"answer": "That is not in the documents.", "not_in_documents": True,
                "citations": [], "confidence": 0.9}

    doc, sec = best
    if flaky and b == 1:  # failure mode: cites the wrong section
        other = next(s for d in DOCS for s in d["sections"] if s["id"] != sec["id"])
        return {"answer": sec["text"], "not_in_documents": False,
                "citations": [{"doc_id": doc["doc_id"], "section": other["id"], "quote": other["text"][:60]}],
                "confidence": 0.82}
    if flaky and b == 2:  # failure mode: hallucinated quote
        return {"answer": sec["text"], "not_in_documents": False,
                "citations": [{"doc_id": doc["doc_id"], "section": sec["id"], "quote": "as approved by the board in 2019"}],
                "confidence": 0.77}
    return {"answer": sec["text"], "not_in_documents": False,
            "citations": [{"doc_id": doc["doc_id"], "section": sec["id"], "quote": sec["text"][:60]}],
            "confidence": 0.93}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp", required=True)
    ap.add_argument("--out", dest="out", required=True)
    args = ap.parse_args()
    mode = os.environ.get("FAKE_AGENT_MODE", "flaky")
    cap = float(os.environ.get("MHP_MAX_USD_PER_RUN", "2.00"))
    spent = 0.0
    with open(args.inp, encoding="utf-8") as fin, open(args.out, "w", encoding="utf-8") as fout:
        for line in fin:
            if not line.strip():
                continue
            case = json.loads(line)
            if spent + SIM_COST_PER_CASE > cap:
                print("fake_agent: cost cap reached, stopping", file=sys.stderr)
                break
            if mode != "good" and _bucket(case["case_id"]) == 3:
                continue  # failure mode: silently drops a case
            out = answer(case, mode)
            spent += SIM_COST_PER_CASE
            out.update({"case_id": case["case_id"],
                        "usage": {"model": MODEL, "input_tokens": 400, "output_tokens": 80,
                                  "cost_usd": SIM_COST_PER_CASE, "simulated": True}})
            fout.write(json.dumps(out) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
