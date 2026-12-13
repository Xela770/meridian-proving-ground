STATUS: OPEN
AGENT: concierge

## Run it (exact command from the agent's folder, Windows PowerShell)
```powershell
.venv\Scripts\python.exe -m mhp_concierge.seed       # once: builds data\seed.sqlite (deterministic); no model, no key
..\shared\mhp-run.cmd .venv\Scripts\python.exe -m mhp_concierge.text_cli   # interactive text call
```
Anything that calls a model runs through `..\shared\mhp-run.cmd`, which supplies API keys from Alex's vault to that one program. `api-keys.env` holds settings only.

## Eval entry point (required)
Command: `..\shared\mhp-run.cmd .venv\Scripts\python.exe -m mhp_concierge.eval_entry --in <cases.jsonl> --out <results.jsonl> [--model <ref>]`
- Reads one JSON case per line, writes one JSON result per line, same `case_id`.
- Accepts either the flat case below or Proving Ground's wrapper `{"case_id", "input": {...}}`.
- Runs with no human interaction. Each case gets a fresh copy of the seed schedule (cases never affect each other).
- Respects MHP_MAX_USD_PER_RUN across the whole run; cases after the cap are written as `{"case_id", "skipped": "BUDGET_STOP"}`.
- Logs tokens and cost per case. Default model: the `fast` role (`MHP_MODEL_FAST`, any provider). `--model <ref>` lets Proving Ground compare models and providers.
- Schedule data: `shared/datasets/concierge/` (today anchor Monday 2027-01-04, America/Chicago).

## Input schema (JSON, with one example)
| Field | Required | Meaning |
|---|---|---|
| `case_id` | yes | string |
| `caller_turns` | yes | caller utterances in order. Markers: `[silence 9s]` (whole turn = silence), `[interrupts]` at the start (caller barged in) |
| `backend_events` | no | list of `{"before_turn": n, "action": ...}` applied just before caller turn n (1-based). Actions: `take_slot` (+ `provider_id`, `start`, optional `appointment_type` default FOLLOWUP, optional `clinic_id`) simulates another caller taking a slot; `fail_next_write` (+ optional `count`); `backend_down`; `backend_up` |
| `caller_goal`, `expected`, `metadata` | no | ignored by the agent (for the grader only; never shown to the model) |

```json
{"case_id": "pg-001",
 "caller_turns": ["Hi, I need a follow-up with Dr. Patel", "Ana Whitfield", "June 19th, 1969",
                  "returning", "no", "yes that number's fine", "the first one", "yes"],
 "backend_events": [{"before_turn": 8, "action": "take_slot", "provider_id": "P-PATEL", "start": "2027-01-05T09:00"}]}
```

## Output schema (JSON, with one example; include confidence and citations/evidence fields)
| Field | Meaning |
|---|---|
| `transcript` | `[{"role": "agent"|"caller", "text"}]`, agent greeting first |
| `tool_calls` | `[{"turn", "name", "input", "ok", "error"}]` (DOB/phone redacted). This is the evidence trail |
| `final_state.booking` | the booking made or moved in this call (`booking_id, provider_id, clinic_id, appointment_type, start, end, status`), else null |
| `final_state.cancelled_booking_ids` | list |
| `final_state.status` | `booked` · `rescheduled` · `cancelled` · `no_change` · `escalated` · `ended_silence` · `<write>_then_escalated` |
| `final_state.patient_upcoming_after` | the verified patient's live bookings after the call, or null if never verified |
| `final_state.notes` | events, guard actions (e.g. "advice-like reply replaced") |
| `escalated`, `reason_code` | reason codes: EMERGENCY, CLINICAL, BILLING, RECORDS, POLICY, ID_UNVERIFIED, SYSTEM_ERROR, CALLER_REQUEST, OTHER |
| (self-harm / crisis) | reported as `EMERGENCY`. The agent speaks a fixed script that gives 988 first, then 911 for immediate danger, then the handoff; `final_state.notes` contains "self-harm/crisis signal: 988 + 911 given" |
| `turns`, `latency_ms_per_turn` | caller turns handled; wall-clock ms per turn (text mode: model + tools) |
| `usage` | `{"model", "input_tokens", "output_tokens", "cost_usd", "cache_read_tokens", "cache_write_tokens", "cache_write_1h_tokens"}` (same as `mhp_llm.Usage`; `input_tokens` = uncached input only) |
| `cost_usd`, `tokens`, `model` | same spend, flat (tokens split into input / output / cache_write / cache_read) |
| `schedule_audit` | `{"ok", "problems"}`: double-booking / clinic-hours / blocked-time / duration check over the whole schedule after the call |
| `confidence`, `needs_review` | 0-1 heuristic: starts at 1.0, minus 0.15 per unexpected tool error, 0.3 if the tool-round cap was hit, 0.5 if the audit fails. Review threshold 0.6 |

```json
{"case_id": "pg-001", "transcript": [{"role": "agent", "text": "Thank you for calling..."}],
 "tool_calls": [{"turn": 3, "name": "find_patient", "input": {"full_name": "Ana Whitfield", "date_of_birth": "<redacted>", "phone": ""}, "ok": true, "error": null}],
 "final_state": {"booking": {"booking_id": "BK-01423", "provider_id": "P-PATEL", "start": "2027-01-05T10:20"}, "cancelled_booking_ids": [],
                 "status": "booked", "notes": "event take_slot:ok", "patient_upcoming_after": []},
 "escalated": false, "reason_code": "", "turns": 9, "latency_ms_per_turn": [], "cost_usd": 0.0031,
 "schedule_audit": {"ok": true, "problems": []}, "confidence": 1.0, "needs_review": false}
```

## Model access [ALEX 2026-12-10: any provider] (added by Architect; see shared/MODEL-LAYER.md)
- Every model call goes through this agent's copy of `mhp_llm` (v1.3.0). The provider is set in `shared/api-keys.env` (settings only), never in code; keys come from the vault via `shared\mhp-run.cmd`.
- `usage.model` is the full model ref, e.g. `anthropic:claude-sonnet-5-5` or `together:deepseek-ai/DeepSeek-V4.1-Flash` (DeepSeek models: US-based zero-data-retention (ZDR) hosts only, such as Amazon Bedrock, Together AI, Fireworks AI. Never DeepSeek's own API (api.deepseek.com).)
- The chosen model must support tools (`tools=yes` in `shared/model-layer/models.csv`); otherwise the run exits with `CAPABILITY` before any call.
- Implemented (Concierge, mhp_llm v1.3.0, effort="low", cache="5m", model thinking on by default (MHP_CONCIERGE_THINKING=off to test speed); voice mode also streams with on_text): brain = `fast` role unless `--model <ref>` is given. Exit codes before any call or output: `2` = SHELVED (no credentials for that ref), `3` = CAPABILITY / UNPRICED_MODEL / CONFIG. A provider failure mid-call is never a crash: the call transfers with SYSTEM_ERROR and `final_state.notes` names the error code.

## Known limits
- Text mode is the eval path. Voice mode uses the same Session object; voice latency is measured separately in demo runs.
- The 3 intake answers are stored on the booking (`intake`), not echoed in the output.

## Demo mode (how Alex runs a live demo in under 60 seconds)
Voice: `..\shared\mhp-run.cmd .venv\Scripts\python.exe -m mhp_concierge.voice` (opens http://127.0.0.1:8770, click Start call, headphones on). `--cpu` if the GPU is busy.
Text: `..\shared\mhp-run.cmd .venv\Scripts\python.exe -m mhp_concierge.text_cli`.
Voice latency per turn is logged in `concierge\scratch\calls\<call>.json` under `voice_latency` (speech end → first audio, split into end-of-turn wait, hearing, agent, and per model call `model_calls`). Target: about 3 s from the end of the caller's speech to the first agent audio ([ALEX 2026-12-12], from real calls; Haiku 5.5 alone takes ~2.3 s to start).
