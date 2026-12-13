STATUS: STABLE
AGENT: ledger
UPDATED: 2026-12-13 10:50 (America/Chicago)

## Run it (exact command from the agent's folder, Windows PowerShell)
```powershell
cd <workspace>\meridian-health-partners\ledger
.venv\Scripts\Activate.ps1
python -m ledger_ap.synth.build        # once: builds reference data + synthetic invoices (fixed seed)
```

## Eval entry point (required)
Batch: `..\shared\mhp-run.cmd .\.venv\Scripts\python.exe -m ledger_ap.eval_entry --in <cases.jsonl> --out <results.jsonl> [--db <store.db>] [--model <ref>]`
Single file: `..\shared\mhp-run.cmd .\.venv\Scripts\python.exe -m ledger_ap.eval_entry <invoice file> [--model <ref>]` (prints one result to stdout)
- `mhp-run.cmd` supplies the model keys from Alex's vault to this one program (see shared/MODEL-LAYER.md, "Where keys
  come from"). Without it, no key is present and every case returns `EXTRACTION_FAILED` with an error starting `SHELVED:`.
- Reads one JSON case per line, writes one JSON result per line, same `case_id`, same order.
- Runs with no human interaction. Progress goes to stderr; results only to `--out`.
- Respects `MHP_MAX_USD_PER_RUN`: after the cap, remaining cases are still written, routed `review` with reason
  `SPEND_CAP_REACHED` and an `error` field. Token cost per case is in `cost_usd`.
- `--db`: the SQLite store holding the audit log and the memory of earlier documents (used for duplicate checks).
  Use a fresh path per suite for repeatable runs. Re-running the identical file is never flagged as a duplicate of itself.

## Input schema
One line per case. `file` is a `.pdf` (digital or scanned), `.png` or `.jpg` vendor invoice; relative paths resolve
from the cases file's folder.
```json
{"case_id": "pg-0001", "file": "invoices/some-invoice.pdf"}
```
Reference data the rules check against (published, read-only): `../datasets/ledger/` (vendor master, POs, PO lines,
payment history). An invoice is judged against these tables, so test invoices should use vendors/POs from them when a
"clean" outcome is intended.

## Output schema
```json
{
  "case_id": "pg-0001",
  "fields": {
    "vendor_name":   {"value": "Cedarline Medical Supply LLC", "confidence": 0.97},
    "invoice_number":{"value": "INV-37805", "confidence": 0.98},
    "invoice_date":  {"value": "2026-12-01", "confidence": 0.96},
    "total":         {"value": 437.60, "confidence": 0.97}
  },
  "line_items": [
    {"description": "Nitrile exam gloves, box of 100", "quantity": 10, "unit_price": 8.40, "extended_amount": 84.00, "confidence": 0.96}
  ],
  "validation": [
    {"rule": "MATH_LINES", "passed": true, "detail": "all 2 lines multiply correctly"},
    {"rule": "MATH_SUBTOTAL", "passed": false, "detail": "line amounts add up to $397.60; subtotal shows $437.60 (difference $40.00)"}
  ],
  "route": "review",
  "reasons": ["MATH_SUBTOTAL"],
  "cost_usd": 0.0213,
  "latency_ms": 6120,
  "confidence": 0.93,
  "vision": true,
  "usage": {"model": "anthropic:claude-sonnet-5-5", "input_tokens": 5210, "output_tokens": 1830, "cost_usd": 0.0213,
            "cache_read_tokens": 0, "cache_write_tokens": 0}
}
```
- `fields` always has these 16 keys: vendor_name, vendor_id, invoice_number, invoice_date, due_date, po_number, currency,
  subtotal, tax, tax_rate, shipping, discount, total, remit_to, payment_terms, remit_change_notice.
  `value` is null when the document does not show the field.
- Values: dates ISO `YYYY-MM-DD`; if a printed date is not a real date (e.g. Feb 30) the printed text is kept as-is.
  Money as numbers in USD. `tax_rate` as a fraction (0.07). `discount` positive. Text fields as printed.
  Values are never altered to make a rule pass.
- `confidence`: 0-1, built from evidence (OCR word confidence for the exact characters, whether the value is found where
  the model says it is, legibility, format parse), not the model's self-rating. For a null value, confidence that the field
  is truly absent.
- `validation`: every rule that ran, in fixed order. A rule that could not run (inputs missing) reports `passed: true`
  with detail starting `SKIPPED:`. Rule IDs: MATH_LINES, MATH_SUBTOTAL, MATH_TOTAL, TAX_SANITY, DUP_EXACT, DUP_NEAR,
  VENDOR_UNKNOWN, REMIT_CHANGED, PO_MISSING, PO_NOT_FOUND, PO_MISMATCH, DATE_SANITY.
  PO_NOT_FOUND = the PO number is in no PO record ("PO-460100", "PO 460100", "#460100" count as the same number).
  PO_MISMATCH = the PO exists but disagrees with the invoice: another vendor's PO, total or lines outside tolerance.
- `route`: `auto_approve` | `review` | `reject`.
  reject = exact duplicate (DUP_EXACT), or vendor not in master with no valid PO. Never on confidence alone.
  review = any other failed rule, a required field missing or under its threshold, or a doubtful line item.
  auto_approve = every rule passed and every required field met its threshold.
- `reasons` (UPPER_SNAKE): failed rule IDs, plus `LOW_CONFIDENCE:<field>`, `LOW_CONFIDENCE:line_item_<n>`,
  `FIELD_MISSING:<field>`, `EXTRACTION_FAILED`, `SPEND_CAP_REACHED`, `FILE_NOT_FOUND`.
- Thresholds: total, subtotal, tax, invoice_number, vendor_name, remit_to and line items >= 0.95; invoice_date, due_date,
  po_number, payment_terms >= 0.90; other fields never block alone.
- `confidence` (top level): the lowest confidence among the values that gate approval (present fields that have a
  threshold, plus every line item). 0.0 when extraction failed.
- `vision`: true = the model read the page images (default since the 2026-12-10 reading test; `LEDGER_READING=hybrid`
  adds the OCR text); false = text-only model, OCR text alone; null = no model call
  (extraction failed before it).
- `usage.model` is the full model ref (provider included). `usage.cost_usd` equals top-level `cost_usd`.
- Optional `error` field appears only when the case could not be processed normally. No credentials for the chosen
  model gives `EXTRACTION_FAILED` with an error starting `SHELVED:`.

## Model access [ALEX 2026-12-10: any provider] (added by Architect; see shared/MODEL-LAYER.md)
- Every model call goes through this agent's copy of `mhp_llm` (v1.2.0). The provider is set in `shared/api-keys.env`, never in code.
- `usage.model` is the full model ref, e.g. `anthropic:claude-sonnet-5-5` or `together:deepseek-ai/DeepSeek-V4.1-Flash` (DeepSeek models: US-based zero-data-retention (ZDR) hosts only, such as Amazon Bedrock, Together AI, Fireworks AI. Never DeepSeek's own API (api.deepseek.com).)
- `--model <ref>` replaces the extraction model for that run.
- Image reading needs a model marked `vision=yes`. With a text-only model, Ledger sends the local OCR text alone and adds `"vision": false` to each result, so scorecards never mix the two modes.

## Known limits
- No goods-receipt data: "three-way match" = invoice vs vendor master vs PO.
- USD only; one synthetic tax jurisdiction (7%) for taxable vendors; MHP purchases are otherwise tax-exempt.
- Duplicate checks see the payment history table plus documents already processed into the same `--db`.

## Demo mode (how Alex runs a live demo in under 60 seconds)
From the ledger folder: `..\shared\mhp-run.cmd .\.venv\Scripts\python.exe -m ledger_ap.demo` (five showcase invoices:
clean, messy scan, line math wrong, bank details changed, already paid; 36 s from a cold start, about $0.10), then
`.\.venv\Scripts\streamlit.exe run review_app.py -- --db scratch\demo\demo.db` to show the review screen.
