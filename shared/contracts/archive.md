STATUS: OPEN
AGENT: archive

## Run it (exact command from the agent's folder, Windows PowerShell)
One-time setup: `powershell -ExecutionPolicy Bypass -File setup.ps1` (creates `.venv`, installs libraries and Tesseract, builds `index\`; no model key needed).
Rebuild the index after the library changes: `.\.venv\Scripts\python.exe -m app.ingest`

## Eval entry point (required)
Command: `..\shared\mhp-run.cmd .\.venv\Scripts\python.exe -m app.eval_entry --in <cases.jsonl> --out <results.jsonl> [--model <ref>]`
- Reads one JSON case per line, writes one JSON result per line, same `case_id`, same order.
- Runs with no human interaction. Stops calling the model once the run's spend reaches `MHP_MAX_USD_PER_RUN`; later cases get `"error": "budget_exceeded"`.
- Token use is logged per case in `tokens`.
- `mhp-run.cmd` supplies the model keys from Alex's vault. Without a key for the configured model it exits with code 2 and scores nothing (it never fakes answers).

## Input schema (JSON, with one example)
`{"case_id": "arc-001", "question": "How many visitors are allowed at the bedside in the ICU?"}`
- `question`: plain English, as staff would ask it. Questions about history ("before", "previous", "used to", "old", a version number) turn on superseded versions; otherwise only current versions are searched.

## Output schema (JSON, with one example; include confidence and citations/evidence fields)
```json
{"case_id": "arc-001",
 "answer": "No more than two visitors may be at the bedside at one time. [ICU-VIS-004 v3 §4.1: \"No more than two (2) visitors may be at the bedside at one time\"]",
 "status": "answered",
 "citations": [{"doc_id": "ICU-VIS-004", "version": "v3", "section": "4.1",
                "quote": "No more than two (2) visitors may be at the bedside at one time"}],
 "confidence": 0.82, "latency_ms": 2140, "cost_usd": 0.0061,
 "tokens": {"input": 1850, "output": 120, "cache_read": 900, "cache_write": 0}}
```
- `status`: `answered` or `not_found`. `not_found` means no passage in the library supports an answer.
- `answer`: each sentence is followed by its citation in brackets: `[DOC-ID vN §x.y: "quote"]`. If the question names a policy number the answer does not come from, the first sentence says that policy does not cover the question and cites its §1.1 purpose.
- `citations`: one per cited answer sentence, in sentence order. `quote` is verbatim from the cited section (checked in code; sentences whose quote fails the check are removed). A quote from a table row starts at the table's column names so its numbers keep their labels; a quote never stops on a condition word (when/if/unless) or a colon.
- `section`: the document's own clause number (e.g. `4.1`); `8` is the revision history table.
- `confidence` (0–1): best re-ranker evidence score × share of claims that passed the quote check, halved if a superseded version was cited for a non-history question. For `not_found`, it is confidence that nothing answers. Suggested human-review threshold: below 0.5.
- `latency_ms`: search + answer, per case. `cost_usd`: model cost for the case.
- Optional `error`: present only if the case could not run (`budget_exceeded` or an exception message).

## Model access [ALEX 2026-12-10: any provider] (added by Architect; see shared/MODEL-LAYER.md)
- Every model call goes through this agent's copy of `mhp_llm` (v1.1.2). The provider is set in `shared/api-keys.env`, never in code.
- `usage.model` is the full model ref, e.g. `anthropic:claude-sonnet-5-5` or `together:deepseek-ai/DeepSeek-V4.1-Flash` (DeepSeek models: US-based zero-data-retention (ZDR) hosts only, such as Amazon Bedrock, Together AI, Fireworks AI. Never DeepSeek's own API (api.deepseek.com).)
- `--model <ref>` replaces the answer model for that run.
- `tokens.cache_read` / `cache_write` are 0 on providers without prompt caching.

## Known limits
- Library = 80 synthetic documents in `shared/datasets/archive/` (67 current, 13 superseded). Questions outside it should be `not_found`.
- Scanned PDFs are read by OCR; tables in scans can come out garbled, so table answers from scans are weaker.
- Embeddings and re-ranker run locally (`BAAI/bge-small-en-v1.5`, `BAAI/bge-reranker-base`); the answer model is the `default` role (`MHP_MODEL_DEFAULT`, any provider) or `--model`.
- The not-found threshold is not yet tuned; it will be tuned on Archive's own self-tests, never on Proving Ground's cases.

## Demo mode (how Alex runs a live demo in under 60 seconds)
`powershell -ExecutionPolicy Bypass -File run_demo.ps1`, then open http://127.0.0.1:8770. Ask a question; click a citation to see the exact passage with its version and effective date.
