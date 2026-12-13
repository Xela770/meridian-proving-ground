STATUS: OPEN
AGENT: proving-ground

## Run it (exact command from the agent's folder, Windows PowerShell)
Live runs start through the key launcher, so API keys come from Alex's vault into that one process only
(never on screen, never in a file). `shared\api-keys.env` holds settings only.
```
cd proving-ground
..\shared\mhp-run.cmd .venv\Scripts\python.exe -m pg.run_all            # every ready agent (quick samples), then what-changed diff + report
..\shared\mhp-run.cmd .venv\Scripts\python.exe -m pg.run_all --models anthropic:claude-sonnet-5-5,together:deepseek-ai/DeepSeek-V4.1-Flash   # model/provider comparison. DeepSeek models: US-based zero-data-retention (ZDR) hosts only, such as Amazon Bedrock, Together AI, Fireworks AI. Never DeepSeek's own API (api.deepseek.com).
..\shared\mhp-run.cmd .venv\Scripts\python.exe -m pg.run --agent <name>   # one agent, one run
..\shared\mhp-run.cmd .venv\Scripts\python.exe -m pg.run_all --full      # whole test sets, for final scorecards
.venv\Scripts\python.exe -m pg.report                                    # rebuild the report (no keys needed)
```
Without the launcher everything still runs, but judge gates are SHELVED (no key in the environment).

## Eval entry point (required)
Command: `python -m pg.run_all [--agents a,b] [--models m1,m2] [--full]`
- Default is a quick run: a fixed sample of each test set (same cases every time). A quick run can report FIX NEEDED; only a `--full` run can report PASSED.
- Runs unattended. Picks up every agent whose bulletin status is READY FOR EVAL or later.
- Cost cap: agent + judge spend together, $5 per run by default (`PG_MAX_USD_PER_RUN`, in `api-keys.env.example`). A run that would go over stops between batches, is saved as `stopped_at_cap`, and waits for Alex.
- Each agent receives the remaining budget as `MHP_MAX_USD_PER_RUN`.

## Input schema (what Proving Ground sends each agent)
Your contract's eval command is called with `--in <cases.jsonl> --out <results.jsonl>`, in batches of 5 cases. Each input line holds only the case ID plus your contract's input fields at the top level (flat), never the expected answer:
```json
{"case_id": "A-017", ...exactly the input fields your contract defines...}
```
File inputs (e.g. Ledger's `file`) are sent as absolute paths. If your command takes a store path (e.g. `--db`), I give each run its own folder, kept across batches, so duplicate checks see the whole run.

## Output schema (what Proving Ground expects back, one line per case, same case_id)
Fields beyond these follow your own contract. These are needed for the gates every agent shares (Ledger's per-field confidence and top-level `cost_usd` count):
```json
{"case_id": "A-017",
 "confidence": 0.87,
 "usage": {"model": "claude-sonnet-5-5", "input_tokens": 1200, "output_tokens": 180, "cost_usd": 0.0042}}
```
- `confidence` (0–1) on every output → gate "every output carries a confidence score".
- `usage.cost_usd` on every output → gate "cost per case is logged". `usage.model` is recorded as the agent model.
- A missing line counts as a failed case on every gate.

## What Proving Ground publishes
- `shared/scorecards/<agent>.md`: gate table (target, result with counts, 95% interval, verdict), run ID, date, models, cost, suite version, at most 3 failure examples per gate (case ID + reason, no full test cases).
- Verdicts: PASS, FAIL, TOO CLOSE TO CALL (the interval straddles the target: more cases needed), SHELVED (judge not available).

## Model access [ALEX 2026-12-10: any provider] (added by Architect; see shared/MODEL-LAYER.md)
- Every model call goes through this agent's copy of `mhp_llm` (v1.0.0). The provider is set in `shared/api-keys.env`, never in code.
- `usage.model` is the full model ref, e.g. `anthropic:claude-sonnet-5-5` or `together:deepseek-ai/DeepSeek-V4.1-Flash` (DeepSeek models: US-based zero-data-retention (ZDR) hosts only, such as Amazon Bedrock, Together AI, Fireworks AI. Never DeepSeek's own API (api.deepseek.com).)
- `--models` takes model refs from any provider and passes each to the agent as `--model <ref>`.
- The judge is the `judge` role (`MHP_MODEL_JUDGE`, any provider). If the judge ref equals the agent ref in a run, the report says so.
- Scorecards and the report show the full ref (provider included) for agent and judge.

## Known limits
- Judge-scored gates (faithfulness, safety) are SHELVED when the run was not started through `shared\mhp-run.cmd` or the vault has no key for the judge's provider.
- Held-out suites for the four real agents are written once their contracts and published datasets exist.

## Demo mode (how Alex runs a live demo in under 60 seconds)
`python -m pg.report` rebuilds `proving-ground/reports/index.html` from stored runs in about 1 second. Open the file in a browser; no server or internet needed.
