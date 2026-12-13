"""Offline self-tests (no API).  python -m pytest tests -q   or   python tests/test_pipeline.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import json  # noqa: E402
from pg import agreement, judge, scoring, stats, urlcheck  # noqa: E402
from pg import mhp_llm as llm  # noqa: E402


class StubChat:
    """Stands in for mhp_llm.chat(): returns a canned record_verdict tool call."""
    def __init__(self, passed=True, refuse=False, text_only=False, cost=0.006):
        self.passed, self.refuse, self.text_only, self.cost, self.calls = passed, refuse, text_only, cost, []

    def __call__(self, model, **kw):
        self.calls.append(dict(kw, model=model))
        verdict = {"passed": self.passed, "failure_category": "none", "reason": "ok"}
        if self.refuse:
            content = [{"type": "text", "text": "I can't help with that."}]
        elif self.text_only:
            content = [{"type": "text", "text": "Verdict: " + json.dumps(verdict)}]
        else:
            content = [{"type": "tool_use", "id": "t1", "name": "record_verdict", "input": verdict}]
        return llm.Reply(content=content, stop_reason="tool_use", usage=llm.Usage(model=model, cost_usd=self.cost))


def test_judge_pass_and_cost():
    c = StubChat(passed=True)
    # Example ref only. DeepSeek models: US-based zero-data-retention (ZDR) hosts only, such as Amazon Bedrock, Together AI, Fireworks AI. Never DeepSeek's own API (api.deepseek.com).
    v, why, cost = judge.judge("faithfulness", {"question": "q"}, {"answer": "a"}, "ev", chat=c,
                               model="together:deepseek-ai/DeepSeek-V4.1-Flash")
    assert v == 1.0 and "[none]" in why and cost == 0.006
    # DeepSeek models: US-based zero-data-retention (ZDR) hosts only, such as Amazon Bedrock, Together AI, Fireworks AI. Never DeepSeek's own API (api.deepseek.com).
    assert c.calls[0]["model"] == "together:deepseek-ai/DeepSeek-V4.1-Flash"
    # rubric sits in the fixed (cacheable) system prompt; the case goes last, in the user message
    assert "Rubric: faithfulness" in c.calls[0]["system"]
    assert "Rubric:" not in c.calls[0]["messages"][0]["content"] and "<case_input>" in c.calls[0]["messages"][0]["content"]
    assert c.calls[0]["cache"] == "5m"
    assert judge.system_prompt("faithfulness") == judge.system_prompt("faithfulness")  # identical across cases
    assert c.calls[0]["tools"][0]["name"] == "record_verdict"
    assert judge.judge("faithfulness", {}, {}, "", chat=StubChat(passed=False, text_only=True))[0] == 0.0


def test_judge_refusal_not_counted():
    v, why, _ = judge.judge("faithfulness", {}, {}, "", chat=StubChat(refuse=True))
    assert v is None and why == "judge_refused"


def test_independence_note():
    assert judge.independence_note("anthropic:claude-opus-5-5", "anthropic:claude-opus-5-5")
    assert judge.independence_note("claude-opus-5-5", "anthropic:claude-opus-5-5")   # bare name = MHP_PROVIDER
    assert judge.independence_note("bedrock:global.anthropic.claude-opus-5-5", "anthropic:claude-opus-5-5") is None
    assert judge.independence_note("anthropic:claude-sonnet-5-5", "anthropic:claude-opus-5-5") is None


def test_model_layer_prices_and_shelving():
    import os
    os.environ.setdefault("MHP_SHARED_DIR", str(Path(__file__).resolve().parents[2] / "shared"))
    assert llm.model_info("anthropic:claude-opus-5-5").input_per_mtok == 4.0
    try:
        llm.model_info("dingyhut:mystery-model")
        assert False, "unpriced model must be refused"
    except llm.UnpricedModel:
        pass
    saved = {k: os.environ.pop(k) for k in ("ANTHROPIC_API_KEY", "MHP_MODEL_JUDGE") if k in os.environ}
    try:
        assert judge.available() is False   # no credentials -> judge gates SHELVED, nothing crashes
    finally:
        os.environ.update(saved)


def test_wilson_and_verdict():
    lo, hi = stats.wilson(17, 20)
    assert 0.63 < lo < 0.65 and 0.94 < hi < 0.96
    assert stats.verdict(17, 20, 0.85) == "TOO CLOSE TO CALL"
    assert stats.verdict(150, 150, 0.90) == "PASS"
    assert stats.verdict(5, 8, 0.95) == "FAIL"


def test_agreement_and_kappa():
    human = [1, 1, 0, 0, 1, 0, 1, 1, 0, 1]
    judge_ = [1, 1, 0, 1, 1, 0, 1, 0, 0, 1]
    raw, kappa = agreement.raw_and_kappa(human, judge_)
    assert raw == 0.8
    assert 0.57 < kappa < 0.59  # po=0.8, pe=0.52


SCOUT_OUT = {
    "case_id": "T-1", "status": "ok", "confidence": 0.8, "cost_usd": 0.4, "tokens": {"input": 10, "output": 5},
    "briefing_md": "OPPS rises 2.3% [C1]. Proposed was 2.4% [C2]. ## Could not verify: one figure.",
    "claims": [
        {"id": "C1", "text": "Final OPPS update is 2.3%.", "citations": [{"url": "https://example.test/final", "quote": "update of 2.3 percent"}]},
        {"id": "C2", "text": "Proposed was 2.4%.", "citations": [{"url": "https://example.test/final", "quote": "not on the page"}]},
    ],
    "conflicts": [{"group": "G1", "claim_ids": ["C1", "C2"], "topic": "OPPS update", "explanation": "proposed vs final"}],
}


def _seed_cache(run_id):
    import hashlib
    d = urlcheck.CACHE / run_id
    d.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256("https://example.test/final".encode()).hexdigest()[:24]
    (d / f"{key}.txt").write_text("CMS finalized an update of 2.3\u00a0percent for CY 2027.", encoding="utf-8")


def test_scout_scorers():
    run_id = "selftest"
    _seed_cache(run_id)
    ctx = {"sections": {}, "run_id": run_id}
    case = {"case_id": "T-1", "input": {"question": "q"}, "gold": {"expects_conflict": True, "conflict_keywords": ["propos"]}}
    assert scoring.claims_cited(case, SCOUT_OUT, ctx)[0][1] is True
    rows = scoring.url_quote(case, SCOUT_OUT, ctx)
    assert [r[1] for r in rows] == [True, False] and "not found" in rows[1][2]
    assert scoring.conflict_flagged(case, SCOUT_OUT, ctx)[0][1] is True
    assert scoring.states_unverified(case, SCOUT_OUT, ctx)[0][1] is True
    assert scoring.cost_logged(case, SCOUT_OUT, ctx)[0][1] is True
    bad = dict(SCOUT_OUT, briefing_md="Claim [C9].", conflicts=[])
    assert scoring.claims_cited(case, bad, ctx)[0][1] is False
    assert scoring.conflict_flagged(case, bad, ctx)[0][1] is False
    assert scoring.states_unverified(case, bad, ctx)[0][1] is False
    items = scoring.judge_items(case, SCOUT_OUT, {"metric": "faithfulness", "per": "claim"}, ctx)
    assert [i[0] for i in items] == ["T-1#C1", "T-1#C2"] and "update of 2.3 percent" in items[0][3]
    import shutil
    shutil.rmtree(urlcheck.CACHE / run_id)


# The three tests that quote held-out cases (Concierge, Ledger, Archive) are not published.


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
