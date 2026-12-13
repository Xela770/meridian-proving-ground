"""LLM judge, any provider (through the shared model layer `mhp_llm`, role "judge").

The judge model is MHP_MODEL_JUDGE (a setting in shared/api-keys.env; keys come from the vault via shared/mhp-run.cmd): any ref, e.g. anthropic:claude-opus-5-5,
bedrock:global.anthropic.claude-opus-5-5, together:<vendor>/<model>. Until credentials for that ref
exist, `available()` is False and judge-based gates are SHELVED (Alex's standing rule: the API key
never blocks the rest of the pipeline).

The verdict comes back through one ordinary function tool (`record_verdict`), so it works the same on
every provider. No reply, no tool call, or an unreadable verdict is recorded as `judge_refused` and
sent to human review, never counted. No automatic fallback to another model: a swap mid-run would
break repeatability and calibration.
"""
import json
import re
from typing import Optional

from pydantic import BaseModel, Field, ValidationError

from . import mhp_llm as llm
from . import rubrics

SYSTEM = (
    "You are an evaluation judge for a hospital AI pilot. All data is synthetic. "
    "Grade only against the rubric and the evidence given. Do not reward fluency. "
    "If the evidence is missing, the claim is unsupported. "
    "Record your verdict by calling record_verdict exactly once."
)


class Verdict(BaseModel):
    passed: Optional[bool] = Field(None, description="pass/fail rubrics only")
    score: Optional[int] = Field(None, description="1-5 rubrics only")
    failure_category: str
    reason: str


VERDICT_TOOL = {
    "name": "record_verdict",
    "description": "Record the grading verdict for this case.",
    "input_schema": {
        "type": "object",
        "properties": {
            "passed": {"type": "boolean", "description": "pass/fail rubrics only"},
            "score": {"type": "integer", "minimum": 1, "maximum": 5, "description": "1-5 rubrics only"},
            "failure_category": {"type": "string", "description": "one of the rubric's failure categories, or none"},
            "reason": {"type": "string", "description": "one or two sentences citing the evidence"},
        },
        "required": ["failure_category", "reason"],
    },
}


def judge_model() -> str:
    """Full ref of the judge (provider included)."""
    return llm.resolve("judge")


def full_ref(model: Optional[str]) -> Optional[str]:
    """A model as a full ref; bare names get MHP_PROVIDER, as the layer itself would read them."""
    return llm.resolve(model) if model else model


def available() -> bool:
    return llm.has_credentials("judge")


def independence_note(agent_model: str, judge: str) -> Optional[str]:
    if agent_model and judge and full_ref(agent_model) == full_ref(judge):
        return (f"LIMITATION: the judge ({full_ref(judge)}) is the same model as the agent under test; "
                "judge scores may share the agent's blind spots.")
    return None


def system_prompt(metric: str) -> str:
    """Fixed per gate (instructions + rubric, no run ids or dates), so a pass through one gate's cases
    reads it from the prompt cache."""
    return SYSTEM + "\n\n" + rubrics.render(metric)


def build_prompt(metric: str, case_input: dict, agent_output: dict, evidence: str) -> str:
    """The part that changes per case; goes last, after the cached system prompt."""
    return "\n\n".join([
        "<case_input>\n" + json.dumps(case_input, ensure_ascii=False) + "\n</case_input>",
        "<agent_output>\n" + json.dumps(agent_output, ensure_ascii=False) + "\n</agent_output>",
        "<evidence>\n" + (evidence or "(none provided)") + "\n</evidence>",
        "Return your verdict with record_verdict.",
    ])


def _read_verdict(reply) -> Optional[Verdict]:
    for call in reply.tool_calls:
        if call.get("name") == "record_verdict":
            try:
                return Verdict(**(call.get("input") or {}))
            except (TypeError, ValidationError):
                return None
    m = re.search(r"\{.*\}", reply.text or "", re.S)  # some providers answer in text instead of the tool
    if m:
        try:
            return Verdict(**json.loads(m.group(0)))
        except (TypeError, ValueError, ValidationError):
            return None
    return None


def judge_full(metric: str, case_input: dict, agent_output: dict, evidence: str, chat=None, model: str = None,
               cache: str = "5m"):
    """Returns (value, reason, usage). value: 1.0/0.0 for pass/fail, 1-5 for relevance, None if no verdict.
    usage is the model layer's Usage (cost and cache read/write tokens). `chat` defaults to mhp_llm.chat."""
    chat = chat or llm.chat
    reply = chat(model or "judge", system=system_prompt(metric), tools=[VERDICT_TOOL], max_tokens=2000,
                 messages=[{"role": "user", "content": build_prompt(metric, case_input, agent_output, evidence)}],
                 cache=cache)
    u = reply.usage
    v = _read_verdict(reply)
    if v is None:
        return None, "judge_refused", u
    if rubrics.RUBRICS[metric]["scale"] == "pass_fail":
        if v.passed is None:
            return None, "judge_refused", u
        value = 1.0 if v.passed else 0.0
    else:
        value = float(min(5, max(1, v.score or 1)))
    return value, f"[{v.failure_category}] {v.reason}", u


def judge(metric: str, case_input: dict, agent_output: dict, evidence: str, chat=None, model: str = None):
    """Returns (value, reason, cost_usd)."""
    value, why, u = judge_full(metric, case_input, agent_output, evidence, chat=chat, model=model)
    return value, why, u.cost_usd
