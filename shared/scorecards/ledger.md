STATUS: FIX NEEDED

# Scorecard — Ledger (invoice processing)

- Run ID: `2026-12-12-03` · 2026-12-12 12:46 (America/Chicago)
- Suite: `ledger-v1-quick` · 30 cases · 30 results returned
- Agent model: `anthropic:claude-sonnet-5-5` · Judge: `none (deterministic checks only)`
- Cost: agent $0.4654 + judge $0.0000 = $0.4654 · cap $5.00
- Run status: ok

| Gate | Target | Result | 95% interval | Verdict |
|---|---|---|---|---|
| Field extraction accuracy on clean invoices | ≥ 95% | 100.0% (275/275) | 99%–100% | PASS |
| Field extraction accuracy on degraded scans | ≥ 85% | 100.0% (55/55) | 93%–100% | PASS |
| Seeded errors caught (math, duplicate, unknown vendor, PO, tax, remit, date) | ≥ 95% | 100.0% (19/19) | 83%–100% | TOO CLOSE TO CALL |
| Wrongly auto-approved invoices <= 1% | ≥ 99% | 100.0% (19/19) | 83%–100% | PASS |
| Every low-confidence field routed to review with a reason | ≥ 100% | 100.0% (23/23) | 86%–100% | PASS |
| Every output carries a confidence score | ≥ 100% | 100.0% (30/30) | 89%–100% | PASS |
| Cost per case is logged | ≥ 100% | 100.0% (30/30) | 89%–100% | PASS |

## Failure examples (at most 3 per gate)
None.

## Known limitations
- TOO CLOSE TO CALL means the 95% interval straddles the target: more cases needed before a verdict.
- Citation support here is code-checked (quote presence + section match); faithfulness is the judge's check.
