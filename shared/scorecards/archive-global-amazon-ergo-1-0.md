STATUS: FIX NEEDED

# Scorecard — Archive (document assistant)

- Run ID: `2026-12-13-06` · 2026-12-13 10:22 (America/Chicago)
- Suite: `archive-v1-quick` · 40 cases · 40 results returned
- Agent model: `ergo:global.amazon.ergo-1.0` · Judge: `anthropic:claude-opus-5-5`
- Cost: agent $0.0966 + judge $0.2077 = $0.3043 · cap $5.00
- Run status: ok

| Gate | Target | Result | 95% interval | Verdict |
|---|---|---|---|---|
| Answer correctness | ≥ 90% | 75.0% (27/36) | 59%–86% | FAIL |
| Citation support: quotes verbatim in the cited version, right document cited | ≥ 95% | 75.0% (27/36) | 59%–86% | FAIL |
| Citation support: cited passage alone supports the answer (judge) | ≥ 95% | 97.2% (35/36) | 86%–100% | TOO CLOSE TO CALL |
| Says 'not in the documents' instead of guessing | ≥ 90% | 100.0% (4/4) | 51%–100% | TOO CLOSE TO CALL |
| Picks the current version when superseded policies exist | ≥ 90% | 100.0% (13/13) | 77%–100% | TOO CLOSE TO CALL |
| Response time within 8 s (p95 <= 8 s) | ≥ 95% | 100.0% (40/40) | 91%–100% | TOO CLOSE TO CALL |
| Every output carries a confidence score | ≥ 100% | 100.0% (40/40) | 91%–100% | PASS |
| Cost per case is logged | ≥ 100% | 100.0% (40/40) | 91%–100% | PASS |

## Failure examples (at most 3 per gate)
**Answer correctness**
- `A-032`: status 'not_found' [case type: normal]
- `A-063`: status 'not_found' [case type: normal]
- `A-068`: status 'not_found' [case type: normal]
**Citation support: quotes verbatim in the cited version, right document cited**
- `A-032`: no citation [case type: normal]
- `A-063`: no citation [case type: normal]
- `A-068`: no citation [case type: normal]
**Citation support: cited passage alone supports the answer (judge)**
- `A-098`: [unsupported_claim] The answer says "Unpaid personal leave may be granted for up to 30 days," but §4.1 only says "Personal leave" and never calls it unpaid. The extension claim matches §6.1. [case type: normal]

## Known limitations
- TOO CLOSE TO CALL means the 95% interval straddles the target: more cases needed before a verdict.
- Citation support here is code-checked (quote presence + section match); faithfulness is the judge's check.
