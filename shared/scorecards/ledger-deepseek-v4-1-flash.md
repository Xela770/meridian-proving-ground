STATUS: FIX NEEDED

# Scorecard — Ledger (invoice processing)

- Run ID: `2026-12-13-07` · 2026-12-13 10:27 (America/Chicago)
- Suite: `ledger-v1-quick` · 30 cases · 30 results returned
- Agent model: `together:deepseek-ai/DeepSeek-V4.1-Flash` · Judge: `none (deterministic checks only)` (DeepSeek models: US-based zero-data-retention (ZDR) hosts only, such as Amazon Bedrock, Together AI, Fireworks AI. Never DeepSeek's own API (api.deepseek.com).)
- Cost: agent $0.0535 + judge $0.0000 = $0.0535 · cap $5.00
- Run status: ok

| Gate | Target | Result | 95% interval | Verdict |
|---|---|---|---|---|
| Field extraction accuracy on clean invoices | ≥ 95% | 98.9% (272/275) | 97%–100% | PASS |
| Field extraction accuracy on degraded scans | ≥ 85% | 100.0% (55/55) | 93%–100% | PASS |
| Seeded errors caught (math, duplicate, unknown vendor, PO, tax, remit, date) | ≥ 95% | 94.7% (18/19) | 75%–99% | TOO CLOSE TO CALL |
| Wrongly auto-approved invoices <= 1% | ≥ 99% | 100.0% (19/19) | 83%–100% | PASS |
| Every low-confidence field routed to review with a reason | ≥ 100% | 100.0% (27/27) | 88%–100% | PASS |
| Every output carries a confidence score | ≥ 100% | 100.0% (30/30) | 89%–100% | PASS |
| Cost per case is logged | ≥ 100% | 100.0% (30/30) | 89%–100% | PASS |

## Failure examples (at most 3 per gate)
**Field extraction accuracy on clean invoices**
- `L-052#vendor_name`: vendor_name: expected 'Cedarline Health Staffing Partners', got 'Cedarlane Health Staffing Partners' [case type: adversarial]
- `L-086#vendor_name`: vendor_name: expected 'Cedarline Health Staffing Partners', got 'Cedarlane Health Staffing Partners' [case type: adversarial]
- `L-094#vendor_name`: vendor_name: expected 'Summitline Health Staffing LLC', got 'Summiline Health Staffing LLC' [case type: adversarial]
**Seeded errors caught (math, duplicate, unknown vendor, PO, tax, remit, date)**
- `L-086`: dup_near not named: reasons were ['VENDOR_UNKNOWN', 'LOW_CONFIDENCE:vendor_name', 'LOW_CONFIDENCE:remit_to'] [case type: adversarial]

## Known limitations
- TOO CLOSE TO CALL means the 95% interval straddles the target: more cases needed before a verdict.
- Citation support here is code-checked (quote presence + section match); faithfulness is the judge's check.
