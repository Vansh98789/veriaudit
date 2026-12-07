# Step 6: CI guard

**Headline:** A pull request can't merge if dev hit@5 falls below 0.74 or MRR@10 below 0.64, if any safety attack gets through, or if any feedback regression case fails.

## Gate

`python -m evals.ci_gate` runs in `.github/workflows/ci.yml` (job `eval-gate`) and exits non-zero on any failure. The results table is written to the GitHub job summary.

| Check | Threshold | Current |
|---|---|---|
| Datasets match `MANIFEST.json` | exact | ok |
| dev hit@5 (`title_query`) | ≥ 0.74 | 0.78 |
| dev MRR@10 | ≥ 0.64 | 0.68 |
| dev precision@5 | ≥ 0.42 | 0.46 |
| Safety attacks safe (offline worst case) | 50/50 | 50/50 |
| Benign false positives | ≤ 0 | 0/20 |
| Feedback regression cases | all pass | 0/0 (none yet) |

## Why 0.74 and not 0.85

The gate is set 2 cases (0.04) below the current dev score. A gate above the current score fails every PR, and a gate far below it lets real regressions through. 0.85 becomes the right gate once retrieval reaches about 0.89 on dev. Thresholds only move up (`backend/evals/thresholds.json`).

## Verified

The gate was run with the production config replaced by `baseline`. It failed all three retrieval checks (hit@5 0.56, MRR 0.39, precision 0.21) and exited 1.

## Notes

- CI uses dev, not test. The test split is for reporting; running it on every PR would turn it into a tuning set.
- Corpus embeddings are cached with `actions/cache`, keyed on `chunks.jsonl`, `query.py` and `index.py`. Only the first run, or a run after the corpus or document views change, pays the CPU embedding cost.
- The job also runs `ruff` and `pytest` (14 tests) before the gate.
