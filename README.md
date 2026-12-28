# Proving Ground: the independent test bench for four AI systems

> SYNTHETIC — NOT REAL PHI. Meridian Health Partners is a fictional hospital network. All test data is synthetic.

Part of the **Meridian Health Partners AI pilot**: five systems for one fictional client, each tested by an independent evaluation harness.
[Archive](https://github.com/Xela770/meridian-archive) · [Concierge](https://github.com/Xela770/meridian-concierge) · [Ledger](https://github.com/Xela770/meridian-ledger) · [Scout](https://github.com/Xela770/meridian-scout) · [Proving Ground](https://github.com/Xela770/meridian-proving-ground)

## The business problem
A compliance officer can't sign off on AI because a demo looked good. They need evidence that the system is right, that it is safe on the hard cases, that it stays that way after every change, and what it costs. They also need to know whether a cheaper or different model would do the job.

## Lessons learned
Each lesson: what the AI coding agent did by default, and the human decision that steered or fixed it.

- **It tested at full price every time.** *Agent default:* the test bench ran full test sets, about $20 for one full Scout run. *Human correction:* I asked for lower test spend. Routine runs now use fixed samples that cost cents to a few dollars, and a sample run can report FIX NEEDED but can never sign off a PASS.
- **Its own explanation needed checking.** *Agent default:* when Scout's live-search scores moved between days, the bench produced a confident explanation. *Human correction:* I had that explanation checked by four separate AI reviewers, none of them shown it. They agreed on the main cause and corrected several details, and their findings led to the frozen mini web used for grading today.
- **Comparisons depended on one vendor.** *Agent default:* the bench and its AI judge were built around one provider. *Human correction:* I required any model provider for everything, the judge included, and set a hosting rule for open-weight models (US zero-data-retention hosts only). That is what made the three-provider comparison above possible.

## What Proving Ground does
It tests the other four systems the way an auditor would:
- **Separate test sets** in a folder the builders can't open: Archive 171 questions, Concierge 60 scripted callers, Ledger 123 invoices, Scout 40 live-search questions. Scout also has a frozen mini web of 6 questions, which its own builder wrote. Builders get scorecards with at most three failure examples per gate, so they fix causes instead of memorizing answers. Concierge's builder was also given records of its failed calls.
- **Black-box calls only.** Each system is called through the command in its published contract (`shared/contracts/`). Proving Ground never reads their code.
- **Honest verdicts.** Every gate shows the count, a 95% interval and a verdict: PASS, FAIL, or TOO CLOSE TO CALL when the interval straddles the target. For a 100% target (and a 99% target in a small sample), one miss is a FAIL and no misses is a PASS, however few the cases, so read the interval beside it.
- **An AI judge with written rubrics,** used only where code can't decide (does this quote support this claim?). The judge is Claude Opus 5.5, a different model from the agents, and a run flags it if the judge and the agent are the same model.
- **Model comparison.** `--models` runs the same tests across providers and prints what changed.
- **Cost control.** Agent and judge spend both count against a cap ($5 per run by default). Routine runs use fixed samples; full runs are for final scorecards.
- **One-command reruns and a static report** (`reports/index.html`) that opens from disk with no server.

## Results: four systems, three model providers
The Claude results come from 136 test cases: Archive 40, Concierge 60, Ledger 30 and Scout's mini web 6. Archive and Ledger used fixed samples of their larger sets.

**These scores show repaired systems, not first tries.** Fixes were checked on the same cases that exposed the problems. Concierge's code and tests name seven of its 60 callers, and Scout's mini web was written by its builder, so neither is a blind test. On 60 new callers, run once on 2026-12-28, Concierge got 56 right and missed its booking target: 26 of 30 (87%) against 90%. Details are in [its README](https://github.com/Xela770/meridian-concierge#results).

DeepSeek V4.1 Flash ran on Together AI. DeepSeek models: US-based zero-data-retention (ZDR) hosts only, such as Amazon Bedrock, Together AI, Fireworks AI. Never DeepSeek's own API (api.deepseek.com).

| System (main gate) | Claude | DeepSeek V4.1 Flash | Amazon Ergo 1.0 |
|---|---|---|---|
| Archive: answers correct (36 answerable) | **36/36** (Sonnet 5.5) | 33/36 | 27/36 |
| Concierge: bookings done correctly (60 callers) | **60/60** (Haiku 5.5) | 59/60 | 32/60 |
| Ledger: fields read wrong (330 fields) | **0** (Sonnet 5.5) | 3 | not run (no image reading) |
| Ledger: planted problems caught | **19/19** | 18/19 | not run |
| Scout: answer-key facts stated (5 questions) | 4/5 (Sonnet 5.5) | **5/5** | 2/5 |
| Scout: claims supported by their quotes | **64/64** | 89/89 | 68/68 |

**Scout on live search did poorly.** In the live run on record (three questions, Claude), one question got a cited claim and none of the three known disagreements between sources was flagged. See [its scorecard](shared/scorecards/scout.md). That run came before the conflict check was tightened, but Scout flagged no conflicts at all, so a stricter check couldn't change the result. All three mini-web runs used the tightened check. The live-search check itself was never tightened: it still accepts any flag that contains an expected keyword.

**Every scorecard is headed FIX NEEDED.** The heading clears only when every check passes, and TOO CLOSE TO CALL does not count as a pass. On Claude, Archive, Concierge and Ledger failed no check. Scout failed two on the mini web and two on live search. The two mini-web misses came from grading rules that were fixed right after that run. Under the fixed rules, the same answers score 5/5 on key facts and 6/6 on sources. The published 4/5 and 5/6 stay, because the rules changed after the answers were seen.

Every scorecard is in `shared/scorecards/`, named by system and model. Typical cost of one routine run: Concierge $0.06-0.38, Archive $0.23-0.30, Ledger $0.05-0.47, Scout mini web $1.08-1.48, judge included.

## How it is built
| Piece | File |
|---|---|
| Runner: batches of 5, cost cap, per-run store folders | `pg/run.py`, `pg/run_all.py` |
| Scorers per system (code checks first, judge only where needed) | `pg/scoring.py` |
| Judge with rubrics, verdict returned through a function tool (works on any provider) | `pg/judge.py`, `pg/rubrics.py` |
| 95% intervals (Wilson) and verdicts | `pg/stats.py` |
| Cited-link checker for Scout | `pg/urlcheck.py` |
| Run-to-run diff and static report | `pg/diff.py`, `pg/report.py` |
| Judge-vs-human agreement (raw %, kappa, interval) | `pg/agreement.py`, `gold/PROTOCOL.md` |
| Append-only run ledger | SQLite, created on first run |

All model calls go through the shared any-provider layer (`shared/model-layer/mhp_llm.py`), the judge included.

## Limits
- The four systems' test sets are not published here, so the scores stay honest for future runs. A fake agent and its tiny suite are included so the bench can be run end to end.
- Most final scorecards come from fixed samples, not full test sets, which is why many gates read TOO CLOSE TO CALL.
- The AI judge was never compared with a person's grading. The protocol in `gold/PROTOCOL.md` says judge scores should count only after 85% agreement, and that labeling was not done. It affects two checks: whether Archive's cited passage supports the answer, and whether Scout's quote supports the claim. Code scores everything else.
- A single judge model; no panel of judges.

## Run it
Python 3.12. Commands run from `proving-ground/`.
```powershell
python -m pytest -q tests                     # offline self-tests
python -m pg.run --agent fake                 # end-to-end run against the included fake agent
python -m pg.report                           # rebuild reports/index.html
python -m pg.run_all --models anthropic:claude-sonnet-5-5,together:deepseek-ai/DeepSeek-V4.1-Flash
```
The last line compares two models across every ready system (the four systems must sit beside this folder, as in `agents.json`). DeepSeek models: US-based zero-data-retention (ZDR) hosts only, such as Amazon Bedrock, Together AI, Fireworks AI. Never DeepSeek's own API (api.deepseek.com). Keys are given as environment variables and are never stored in the repository.

## Repository map
| Path | What |
|---|---|
| `proving-ground/pg/` | runner, scorers, judge, statistics, report |
| `proving-ground/agents.json` | how each system is called and which gates apply |
| `proving-ground/fake-agent/`, `suites/fake/` | the fake agent used for self-tests |
| `proving-ground/gold/PROTOCOL.md` | how human labels are collected for judge calibration |
| `shared/contracts/` | all five contracts |
| `shared/scorecards/` | every scorecard from the pilot |
| `shared/ACCEPTANCE.md`, `shared/CLIENT-BRIEF.md` | the quality gates and the fictional client |
