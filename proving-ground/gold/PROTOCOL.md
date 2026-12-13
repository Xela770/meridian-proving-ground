# Gold-set labeling protocol

SYNTHETIC — NOT REAL PHI. These files contain held-out test cases: never copy them outside `proving-ground/`.

- **What:** items the LLM judge scores (faithfulness, safety) for Archive, Concierge and Scout. Ledger is code-checked and needs no labels.
- **How many:** about 40 items per agent, ~120 total. Items are sampled across case types (normal, edge, adversarial) so hard cases are included.
- **Who:** Alex labels. Nobody else.
- **How:** open the CSV in Excel. For each row, read the question, the agent's answer and the cited evidence. Then type `PASS` or `FAIL` in the `alex_label` column using the same rubric the judge uses (`pg/rubrics.py`). Add a short note when unsure. The judge's verdict is not shown, so it can't sway you.
- **Scoring:** `python -m pg.agreement score --csv gold/<file>.csv` gives raw agreement, Cohen's kappa (agreement beyond chance) and a 95% interval. Judge scores count on a scorecard only when agreement is at least 85%.
- **Disagreements:** we fix the rubric wording or the judge instructions first. Alex's label changes only if Alex decides it was a mistake, and the change is noted in the CSV's `alex_note`.
- **Re-labeling:** only when the rubric's meaning changes (new `RUBRIC_VERSION`). Wording tweaks reuse existing labels. Any change to the judge model, prompt, rubric or scale requires re-scoring agreement.
