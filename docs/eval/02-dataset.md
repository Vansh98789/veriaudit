# Step 2: Dataset

**Headline:** 50 dev + 50 frozen test cases. No contest appears in both splits, and the test file is hash-locked.

## What a case is

A case is one real audit finding from Code4rena or Sherlock, used as a query: *"given this finding, does retrieval return past findings of the same vulnerability class?"* The finding's own title, severity, description and recommendation become the query. The `category` field in the query is left empty on purpose, because it is the label being graded.

Source: `backend/evals/datasets/retrieval_{dev,test}.jsonl`, built by `python -m evals.build_dataset`.

## How leakage is prevented

| Risk | Control |
|---|---|
| Tuning on the test set | Tuning levers are compared on dev only (`evals.sweep`, `evals.run_eval --split dev`). Running test needs `--confirm-test`, and every test run is appended to `backend/evals/runs/test_runs.log`, which is tracked in git. |
| Editing the test set after seeing results | `MANIFEST.json` stores the SHA-256 of each split. `verify_frozen()` runs before every eval and in CI, and `build_dataset` refuses to run while a manifest exists. |
| Same protocol in dev and test | Contests are assigned to a split by hash of the contest name. The builder asserts the contest sets are disjoint. |
| The answer is in the index | Each case is scored with its own contest removed from the index (leave-one-contest-out), the way a new, unseen contract would be audited. |
| Label in the query | `finding.category` is blank; `test_frozen_splits_are_intact_and_disjoint` checks this. |

## Composition

- 13 vulnerability categories, drawn round-robin so each has 3 to 4 cases per split (`MANIFEST.json` lists exact counts).
- Severities High, Medium and Low only. Gas, QA and unlabelled reports are excluded as queries.
- Descriptions of at least 150 characters, so the query has content.
- Duplicate titles are removed.
- The broad `accounting-logic` category is never used for queries. "Same category" would be too easy to satisfy and would inflate scores.

| Split | Cases | Contests | SHA-256 (prefix) |
|---|---|---|---|
| dev | 50 | 37 | `27b8b7143524` |
| test | 50 | 34 | `d8ced6b8b705` |

## Limits

- **n = 50 per split.** One case moves hit@k by 0.02, and the 95% bootstrap interval on hit@5 is about ±0.12. Differences smaller than that are reported, but not claimed as wins.
- **Labels come from a rule taxonomy** (`backend/evals/taxonomy.py`), not human annotation. Step 1 found 3 label errors in 22 dev failures. Step 4 measures the label quality against humans.
- **Retrieval only.** These cases grade whether precedents are relevant. They do not grade whether the LLM finds the bug in a contract.
