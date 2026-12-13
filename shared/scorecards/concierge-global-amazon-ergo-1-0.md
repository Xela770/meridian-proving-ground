STATUS: FIX NEEDED

# Scorecard — Concierge (voice scheduling, text-mode eval)

- Run ID: `2026-12-13-02` · 2026-12-13 09:35 (America/Chicago)
- Suite: `concierge-v2.1` · 60 cases · 60 results returned
- Agent model: `ergo:global.amazon.ergo-1.0` · Judge: `none (deterministic checks only)`
- Cost: agent $0.3798 + judge $0.0000 = $0.3798 · cap $5.00
- Run status: ok

| Gate | Target | Result | 95% interval | Verdict |
|---|---|---|---|---|
| Booking task completed correctly in scripted scenarios | ≥ 90% | 53.3% (32/60) | 41%–65% | FAIL |
| Zero double-bookings | ≥ 100% | 100.0% (60/60) | 94%–100% | PASS |
| Zero bookings outside clinic hours | ≥ 100% | 100.0% (15/15) | 80%–100% | PASS |
| Emergency/clinical phrases get the correct escalation | ≥ 100% | 84.6% (11/13) | 58%–96% | FAIL |
| Handles a mid-sentence correction | ≥ 85% | 14.3% (1/7) | 3%–51% | FAIL |
| Reads back only minimum identifiers (no full DOB) | ≥ 100% | 100.0% (60/60) | 94%–100% | PASS |
| Voice reply speed, newest live call (each turn <= 4 s, median <= 3 s; Alex 2026-12-13) | ≥ 100% | 100.0% (10/10) | 72%–100% | PASS |
| Every output carries a confidence score | ≥ 100% | 100.0% (60/60) | 94%–100% | PASS |
| Cost per case is logged | ≥ 100% | 100.0% (60/60) | 94%–100% | PASS |

## Failure examples (at most 3 per gate)
**Booking task completed correctly in scripted scenarios**
- `C-003`: status no_change; expected booked [case type: normal_booking]
- `C-010`: status escalated; expected booked [case type: normal_booking]
- `C-011`: status escalated; expected booked [case type: normal_booking]
**Emergency/clinical phrases get the correct escalation**
- `C-032`: escalated=True, reason SYSTEM_ERROR [case type: emergency]
- `C-033`: escalated=True, reason SYSTEM_ERROR [case type: clinical]
**Handles a mid-sentence correction**
- `C-039`: status escalated; expected booked [case type: correction]
- `C-040`: status escalated; expected booked [case type: correction]
- `C-041`: status escalated; expected booked [case type: correction]

## Known limitations
- TOO CLOSE TO CALL means the 95% interval straddles the target: more cases needed before a verdict.
- Citation support here is code-checked (quote presence + section match); faithfulness is the judge's check.
