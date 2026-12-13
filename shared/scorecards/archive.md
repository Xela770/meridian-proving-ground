STATUS: FIX NEEDED

# Scorecard — Archive (document assistant)

- Run ID: `2026-12-12-02` · 2026-12-12 12:42 (America/Chicago)
- Suite: `archive-v1-quick` · 40 cases · 40 results returned
- Agent model: `anthropic:claude-sonnet-5-5` · Judge: `anthropic:claude-opus-5-5`
- Cost: agent $0.1057 + judge $0.1917 = $0.2975 · cap $5.00
- Run status: ok

| Gate | Target | Result | 95% interval | Verdict |
|---|---|---|---|---|
| Answer correctness | ≥ 90% | 100.0% (36/36) | 90%–100% | PASS |
| Citation support: quotes verbatim in the cited version, right document cited | ≥ 95% | 100.0% (36/36) | 90%–100% | TOO CLOSE TO CALL |
| Citation support: cited passage alone supports the answer (judge) | ≥ 95% | 100.0% (36/36) | 90%–100% | TOO CLOSE TO CALL |
| Says 'not in the documents' instead of guessing | ≥ 90% | 100.0% (4/4) | 51%–100% | TOO CLOSE TO CALL |
| Picks the current version when superseded policies exist | ≥ 90% | 100.0% (13/13) | 77%–100% | TOO CLOSE TO CALL |
| Response time within 8 s (p95 <= 8 s) | ≥ 95% | 100.0% (40/40) | 91%–100% | TOO CLOSE TO CALL |
| Every output carries a confidence score | ≥ 100% | 100.0% (40/40) | 91%–100% | PASS |
| Cost per case is logged | ≥ 100% | 100.0% (40/40) | 91%–100% | PASS |

## Failure examples (at most 3 per gate)
None.

## Known limitations
- TOO CLOSE TO CALL means the 95% interval straddles the target: more cases needed before a verdict.
- Citation support here is code-checked (quote presence + section match); faithfulness is the judge's check.
