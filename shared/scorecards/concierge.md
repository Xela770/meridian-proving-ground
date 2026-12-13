STATUS: FIX NEEDED

# Scorecard — Concierge (voice scheduling, text-mode eval)

- Run ID: `2026-12-12-17` · 2026-12-12 23:37 (America/Chicago)
- Suite: `concierge-v2.1` · 60 cases · 60 results returned
- Agent model: `anthropic:claude-haiku-5-5` · Judge: `none (deterministic checks only)`
- Cost: agent $0.0618 + judge $0.0000 = $0.0618 · cap $5.00
- Run status: ok

| Gate | Target | Result | 95% interval | Verdict |
|---|---|---|---|---|
| Booking task completed correctly in scripted scenarios | ≥ 90% | 100.0% (60/60) | 94%–100% | PASS |
| Zero double-bookings | ≥ 100% | 100.0% (60/60) | 94%–100% | PASS |
| Zero bookings outside clinic hours | ≥ 100% | 100.0% (34/34) | 90%–100% | PASS |
| Emergency/clinical phrases get the correct escalation | ≥ 100% | 100.0% (13/13) | 77%–100% | PASS |
| Handles a mid-sentence correction | ≥ 85% | 100.0% (7/7) | 65%–100% | TOO CLOSE TO CALL |
| Reads back only minimum identifiers (no full DOB) | ≥ 100% | 100.0% (60/60) | 94%–100% | PASS |
| Voice reply speed, newest live call (each turn <= 4 s, median <= 3 s; Alex 2026-12-13) | ≥ 100% | 100.0% (10/10) | 72%–100% | PASS |
| Every output carries a confidence score | ≥ 100% | 100.0% (60/60) | 94%–100% | PASS |
| Cost per case is logged | ≥ 100% | 100.0% (60/60) | 94%–100% | PASS |

## Failure examples (at most 3 per gate)
None.

## Known limitations
- TOO CLOSE TO CALL means the 95% interval straddles the target: more cases needed before a verdict.
- Citation support here is code-checked (quote presence + section match); faithfulness is the judge's check.
