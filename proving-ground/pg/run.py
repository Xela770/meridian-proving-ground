"""Unattended runner.   python -m pg.run --agent fake

Calls the agent ONLY through the eval command in agents.json (its contract),
in small batches so the cost cap can stop a run between batches. Stores
everything in data/runs.sqlite and writes a scorecard.
"""
import argparse
import hashlib
import json
import re
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

from . import db, judge, scoring, stats
from . import mhp_llm as llm

ROOT = Path(__file__).resolve().parent.parent
KEYS = ROOT.parent / "shared" / "api-keys.env"
BATCH = 5


def load_env():
    """Load shared/api-keys.env at runtime if present (values are never printed); point the model layer
    at shared/model-layer/models.csv for prices."""
    os.environ.setdefault("MHP_SHARED_DIR", str(KEYS.parent))
    llm.load_env(KEYS)


def read_suite(path: Path):
    lines = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
    header = lines[0] if "suite" in lines[0] else {}
    cases = [l for l in lines if "case_id" in l]
    return header, cases


def _flat(case, cfg):
    """Flat agent input. Keys listed in cfg["file_keys"] are suite-relative paths made absolute."""
    inp = dict(case["input"])
    base = (ROOT / cfg["suite"]).parent
    for k in cfg.get("file_keys", []):
        if inp.get(k):
            inp[k] = str((base / inp[k]).resolve())
    return {"case_id": case["case_id"], **inp}


def call_agent(cfg, batch, budget_left, extra_env=None, run_id="adhoc"):
    """Send only case_id + input (never gold) to the agent; return {case_id: output}, seconds, error.
    {run_dir} in the command is a per-run folder that persists across batches (e.g. an agent's --db store)."""
    run_dir = (ROOT / "data" / "agent_state" / run_id)
    run_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        inp, out = Path(td, "in.jsonl"), Path(td, "out.jsonl")
        inp.write_text("".join(json.dumps(_flat(c, cfg), ensure_ascii=False) + "\n" for c in batch),
                       encoding="utf-8")
        cmd = [a.replace("{in}", str(inp)).replace("{out}", str(out)).replace("{python}", sys.executable)
               .replace("{run_dir}", str(run_dir)) for a in cfg["command"]]
        if cfg.get("model_arg") and (extra_env or {}).get("MHP_MODEL_DEFAULT"):
            cmd += [cfg["model_arg"], extra_env["MHP_MODEL_DEFAULT"]]
        env = {**os.environ, **cfg.get("env", {}), **(extra_env or {}), "MHP_MAX_USD_PER_RUN": f"{max(budget_left, 0):.4f}"}
        for extra in cfg.get("path_prepend", []):  # e.g. a per-user tool install the agent expects on PATH
            env["PATH"] = os.path.expandvars(extra) + os.pathsep + env.get("PATH", "")
        t0 = time.time()
        p = subprocess.run(cmd, cwd=(ROOT / cfg["cwd"]).resolve(), env=env, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=BATCH * 600)
        secs = time.time() - t0
        results = {}
        if out.exists():
            for l in out.read_text(encoding="utf-8").splitlines():
                if l.strip():
                    r = json.loads(l)
                    results[r.get("case_id")] = r
        err = None if p.returncode == 0 else f"exit {p.returncode}: {p.stderr.strip()[-300:]}"
        return results, secs, err


def quick_ids(cfg):
    """Fixed case list for routine quick checks (same cases every time, so runs compare); None = whole suite."""
    path = (ROOT / cfg["suite"]).with_name("quick_v1.txt")
    if not path.exists():
        return None
    return [l.strip() for l in path.read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")]


def _scorecard_path(cfg, extra_env):
    # DeepSeek models: US-based zero-data-retention (ZDR) hosts only, such as Amazon Bedrock, Together AI, Fireworks AI. Never DeepSeek's own API (api.deepseek.com).
    """Runs on a non-default model get their own scorecard (e.g. archive-deepseek.md), so the main one stays put."""
    path = ROOT / cfg["scorecard"]
    model = (extra_env or {}).get("MHP_MODEL_DEFAULT")
    if not model:
        return path
    slug = re.sub(r"[^a-z0-9]+", "-", model.split(":")[-1].split("/")[-1].lower()).strip("-")
    return path.with_name(f"{path.stem}-{slug}{path.suffix}")


def run_agent(agent, variant="default", extra_env=None, size="quick", only=None):
    """One unattended run of one agent. size: "quick" (fixed sample, routine) or "full" (whole suite, final
    scorecard). Returns (run_id, status)."""
    load_env()

    cfg = json.loads((ROOT / "agents.json").read_text(encoding="utf-8"))[agent]
    suite_header, cases = read_suite(ROOT / cfg["suite"])
    suite_version = f"{suite_header.get('suite', agent)}-{suite_header.get('version', '?')}"
    ids = list(only) if only else (quick_ids(cfg) if size == "quick" else None)
    if only:
        missing = set(only) - {c["case_id"] for c in cases}
        if missing:
            raise SystemExit(f"unknown case ids: {sorted(missing)}")
    if ids is not None:
        keep = set(ids)
        cases = [c for c in cases if c["case_id"] in keep]
        suite_version += "-quick"
    sections = scoring.load_sections(ROOT / cfg["docs"] if cfg.get("docs") else None)
    caps = cfg.get("cost_cap_usd") or {}
    if not isinstance(caps, dict):
        caps = {"quick": caps, "full": caps}
    cap = float(caps.get("quick" if ids is not None else "full") or os.environ.get("PG_MAX_USD_PER_RUN", "5.00"))
    judge_metrics = cfg.get("judge_metrics", [])
    judge_on = bool(judge_metrics) and judge.available()
    judge_ref = judge.judge_model() if judge_metrics else None
    if not judge_metrics:
        judge_model = "none (deterministic checks only)"
    elif judge_on:
        judge_model = judge_ref
    else:
        judge_model = f"{judge_ref} (SHELVED: no credentials for its provider)"
    judge_cost = 0.0

    con = db.connect()
    now = datetime.now()
    run_id = db.new_run_id(con, now)
    outputs, agent_cost, simulated, status, reason, t_start = {}, 0.0, False, "ok", None, time.time()

    for i in range(0, len(cases), BATCH):
        batch = cases[i:i + BATCH]
        spent = agent_cost + judge_cost
        per_case = spent / len(outputs) if outputs else 0.0
        if spent + per_case * len(batch) > cap:
            status, reason = "stopped_at_cap", f"next batch would pass ${cap:.2f} (spent ${spent:.2f})"
            break
        res, secs, err = call_agent(cfg, batch, cap - spent, extra_env, run_id)
        for c in batch:
            r = res.get(c["case_id"])
            if r is not None:
                agent_cost += scoring.case_cost(r) or 0.0
                simulated = simulated or bool((r.get("usage") or {}).get("simulated"))
                r["_latency_ms"] = secs * 1000 / max(len(res), 1)  # batch average
            outputs[c["case_id"]] = r
        if err:
            status, reason = "agent_error", err
            break

    # every case came back as an agent-side error: the agent never really ran, so no verdict is meaningful
    got = [o for o in outputs.values() if o is not None]
    if status == "ok" and got and all(o.get("status") == "error" for o in got):
        notes = sorted({str(o.get("stop_note") or o.get("error") or "")[:160] for o in got})
        status, reason = "agent_error", "every case returned status=error: " + "; ".join(notes)[:300]
    # an outside dependency (e.g. Scout's web search) was down for most of the run: not the agent's result
    down = [o for o in got if o.get("status") == "search_unavailable"]
    if status == "ok" and got and len(down) * 2 >= len(got):
        status, reason = "bad_run", f"search unavailable on {len(down)} of {len(got)} cases (agent reported search_unavailable)"

    # ---- score
    judge_names = {jm["metric"] for jm in judge_metrics}
    used = [g["metric"] for g in cfg["gates"] if g["metric"] not in judge_names]
    ctx = {"sections": sections, "run_id": run_id}
    per_metric = {m: [] for m in used}
    judge_calls, judge_stopped = 0, False
    for c in [c for c in cases if c["case_id"] in outputs]:
        o = outputs[c["case_id"]]
        tin, tout = scoring.case_tokens(o)
        con.execute("INSERT INTO cases VALUES (?,?,?,?,?,?,?,?)", (
            run_id, c["case_id"], hashlib.sha256(json.dumps(c["input"], sort_keys=True).encode()).hexdigest()[:16],
            json.dumps(o, ensure_ascii=False) if o is not None else None,
            (o or {}).get("latency_ms", (o or {}).get("_latency_ms")), scoring.case_cost(o), tin, tout))
        for m in used:
            for item, ok, why in scoring.METRICS[m](c, o, ctx):
                per_metric[m].append((item, ok, why))
                con.execute("INSERT INTO scores VALUES (?,?,?,?,?)", (run_id, item, m, 1.0 if ok else 0.0, why))
        for jm in judge_metrics if (judge_on and not judge_stopped) else []:
            for item, case_input, view, evidence in scoring.judge_items(c, o, jm, ctx):
                est = judge_cost / judge_calls if judge_calls else 0.05
                if agent_cost + judge_cost + est > cap:
                    status, reason = "stopped_at_cap", f"judging stopped: next call would pass ${cap:.2f}"
                    judge_stopped = True
                    break
                try:
                    value, why, u = judge.judge_full(jm["metric"], case_input, view, evidence)
                    cost = u.cost_usd
                    con.execute("INSERT INTO judge_usage VALUES (?,?,?,?,?,?,?)", (
                        run_id, item, jm["metric"], u.input_tokens, u.cache_read_tokens, u.cache_write_tokens, cost))
                except llm.ProviderError as e:  # provider failed after retries: item goes to human review
                    value, why, cost = None, f"judge_error: {e}", 0.0
                except llm.LLMError as e:       # config, price or capability problem: stop judging this run
                    status, reason = "judge_error", f"judging stopped: {type(e).__name__}: {e}"
                    judge_stopped = True
                    break
                judge_cost += cost
                judge_calls += 1
                if value is None:
                    continue  # judge refused: goes to human review, not counted
                ok = value >= 1.0 if jm.get("scale", "pass_fail") == "pass_fail" else value >= 4
                per_metric.setdefault(jm["metric"], []).append((item, ok, why))
                con.execute("INSERT INTO scores VALUES (?,?,?,?,?)", (run_id, item, jm["metric"], value, why))
            if judge_stopped:
                break

    gate_rows = []
    for g in cfg["gates"]:
        if g["metric"] in {jm["metric"] for jm in judge_metrics} and not judge_on:
            gate_rows.append((g, 0, 0, 0.0, 0.0, "SHELVED", []))
            con.execute("INSERT INTO gates VALUES (?,?,?,?,?,?,?,?,?)", (
                run_id, g["name"], f">= {g['threshold']:.0%}", None, 0, 0, None, None, "SHELVED"))
            continue
        rows = per_metric.get(g["metric"], [])
        k, n = sum(1 for _, ok, _ in rows if ok), len(rows)
        lo, hi = stats.wilson(k, n)
        v = stats.verdict(k, n, g["threshold"])
        # "every output" gates, and near-zero-tolerance gates (>= 99%) where one miss already breaks the limit
        # (e.g. <= 1% wrongly approved of 78 invoices):
        # one miss is a fail, no interval needed
        if g["threshold"] >= 1.0 or (g["threshold"] >= 0.99 and n and (1 - g["threshold"]) * n < 1):
            v = "PASS" if n and k == n else ("FAIL" if n else "NO DATA")
        tag = {c["case_id"]: (c.get("tags") or ["-"])[0] for c in cases}
        fails = [(cid, f"{why} [case type: {tag.get(cid.split('#')[0], '-')}]") for cid, ok, why in rows if not ok][:3]
        gate_rows.append((g, k, n, lo, hi, v, fails))
        con.execute("INSERT INTO gates VALUES (?,?,?,?,?,?,?,?,?)", (
            run_id, g["name"], f">= {g['threshold']:.0%}", k / n if n else None, k, n, lo, hi, v))

    agent_model = next((scoring.case_model(o) for o in outputs.values() if scoring.case_model(o)), None) \
        or (extra_env or {}).get("MHP_MODEL_DEFAULT") or "default"
    # always provider-qualified, e.g. together:deepseek-ai/DeepSeek-V4.1-Flash
    # (DeepSeek models: US-based zero-data-retention (ZDR) hosts only, such as Amazon Bedrock, Together AI, Fireworks AI. Never DeepSeek's own API (api.deepseek.com).)
    agent_model = judge.full_ref(agent_model)
    duration = time.time() - t_start
    con.execute("INSERT INTO runs VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
        run_id, now.isoformat(timespec="seconds"), agent, suite_version, agent_model, judge_model,
        variant, cap, agent_cost, judge_cost, agent_cost + judge_cost, int(simulated), duration, None,
        len(cases), sum(1 for o in outputs.values() if o is not None), status, reason))
    con.commit()

    write_scorecard(_scorecard_path(cfg, extra_env), cfg, run_id, now, suite_version, agent_model, judge_model,
                    agent_cost, judge_cost, simulated, cap, status, reason, len(cases), outputs, gate_rows)

    print(f"run {run_id}  agent={agent}  status={status}  cost=${agent_cost + judge_cost:.4f}"
          f"{' (simulated)' if simulated else ''}  cases returned {sum(1 for o in outputs.values() if o)}/{len(cases)}")
    for g, k, n, lo, hi, v, _ in gate_rows:
        print(f"  {v:<17} {g['name']}: {k}/{n}" + (f" = {k / n:.1%}" if n else ""))
    print(f"scorecard: {ROOT / cfg['scorecard']}")
    return run_id, status


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--agent", required=True)
    ap.add_argument("--variant", default="default", help="prompt/model variant label recorded with the run")
    ap.add_argument("--full", action="store_true", help="whole test set (final scorecard); default is the quick sample")
    ap.add_argument("--model", help="run the agent on this model ref (endpoint:model) instead of its default")
    ap.add_argument("--cases", help="comma-separated case ids for a targeted recheck (treated like a quick sample)")
    args = ap.parse_args()
    only = [x.strip() for x in args.cases.split(",") if x.strip()] if args.cases else None
    extra = {"MHP_MODEL_DEFAULT": args.model} if args.model else None
    _, status = run_agent(args.agent, args.model or args.variant, extra_env=extra,
                          size="full" if args.full else "quick", only=only)
    return 0 if status == "ok" else 2


def write_scorecard(path, cfg, run_id, now, suite_version, agent_model, judge_model, agent_cost, judge_cost,
                    simulated, cap, status, reason, n_cases, outputs, gate_rows):
    passed = status == "ok" and all(r[5] == "PASS" for r in gate_rows)
    if suite_version.endswith("-quick"):  # a sample can flag problems but cannot sign off a gate
        overall = "QUICK CHECK CLEAN (final verdict needs a full run)" if passed else "FIX NEEDED"
    else:
        overall = "PASSED" if passed else "FIX NEEDED"
    if status in ("bad_run", "agent_error"):  # the agent never really ran: no verdict either way
        overall = f"BAD RUN ({reason}; verdicts below are not meaningful)"
    from . import judge as _judge
    # DeepSeek models: US-based zero-data-retention (ZDR) hosts only, such as Amazon Bedrock, Together AI, Fireworks AI. Never DeepSeek's own API (api.deepseek.com).
    from .report import DEEPSEEK_NOTE
    sim = " (simulated cost)" if simulated else ""
    returned = sum(1 for o in outputs.values() if o is not None)
    L = [f"STATUS: {overall}", "",
         f"# Scorecard — {cfg['label']}", "",
         f"- Run ID: `{run_id}` · {now.strftime('%Y-%m-%d %H:%M')} (America/Chicago)",
         f"- Suite: `{suite_version}` · {n_cases} cases · {returned} results returned",
         f"- Agent model: `{agent_model}` · Judge: `{judge_model}`"
         # DeepSeek models: US-based zero-data-retention (ZDR) hosts only, such as Amazon Bedrock, Together AI, Fireworks AI. Never DeepSeek's own API (api.deepseek.com).
         + (f" ({DEEPSEEK_NOTE})" if "deepseek" in f"{agent_model} {judge_model}".lower() else ""),
         f"- Cost: agent ${agent_cost:.4f} + judge ${judge_cost:.4f} = ${agent_cost + judge_cost:.4f}{sim} · cap ${cap:.2f}",
         f"- Run status: {status}" + (f" — {reason}" if reason else ""), "",
         "| Gate | Target | Result | 95% interval | Verdict |", "|---|---|---|---|---|"]
    for g, k, n, lo, hi, v, _ in gate_rows:
        if v == "SHELVED":
            L.append(f"| {g['name']} | ≥ {g['threshold']:.0%} | not measured | — | SHELVED (judge needs credentials) |")
            continue
        res = f"{k / n:.1%} ({k}/{n})" if n else "no data"
        L.append(f"| {g['name']} | ≥ {g['threshold']:.0%} | {res} | {lo:.0%}–{hi:.0%} | {v} |")
    L += ["", "## Failure examples (at most 3 per gate)"]
    any_fail = False
    for g, k, n, lo, hi, v, fails in gate_rows:
        if fails:
            any_fail = True
            L.append(f"**{g['name']}**")
            L += [f"- `{cid}`: {why}" for cid, why in fails]
    if not any_fail:
        L.append("None.")
    L += ["", "## Known limitations",
          "- TOO CLOSE TO CALL means the 95% interval straddles the target: more cases needed before a verdict.",
          "- Citation support here is code-checked (quote presence + section match); faithfulness is the judge's check."]
    note = _judge.independence_note(agent_model, judge_model.split(" (")[0])
    if note:
        L.append("- " + note)
    if "SHELVED" in judge_model:
        L.append("- Judge-scored gates are SHELVED: start runs through shared\\mhp-run.cmd with a vault key for the judge's provider; "
                 "they count as not passed.")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(L) + "\n", encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
