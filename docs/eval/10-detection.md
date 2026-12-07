# Step 10: Detection eval

**Headline:** On 74 SmartBugs Curated dev contracts, the production audit path found the labelled bug class in **57%** of contracts (reentrancy 16/16, access control 9/9, unchecked low-level calls 9/26). Measured on `gpt-oss-20b` with full contract context. The 3,000-character cutoff that was in production hid every labelled bug line in **18% of contracts**.

The earlier steps measure retrieval and safety. This one measures what a user cares about most: **does VeriAudit find the bug?**

## Setup

| | |
|---|---|
| Dataset | [SmartBugs Curated](https://github.com/smartbugs/smartbugs-curated) at commit `230e649` (Apache-2.0): 143 vulnerable contracts, one DASP category each, with labelled lines |
| Split | 74 dev / 69 test, stratified by category, hash-locked in `MANIFEST.json` |
| Leak removal | Every comment is blanked before the model sees the code: the upstream files contain `// <yes> <report> REENTRANCY`, `@vulnerable_at_lines`, and hints such as "an underflow can be caused here". Line numbers are preserved. |
| System under test | Production `analyze_with_llm` (guardrails, JSON mode, output cap). LLM path only, with no Slither or AST input (see "Not measured"). |
| Grader | Rule-based, $0 (`backend/evals/detection/taxonomy.py`). Each finding's title or category is mapped onto the 10 DASP categories. Info-severity findings and guardrail findings are not counted. |

## Metrics

| Metric | Definition |
|---|---|
| Recall | Share of contracts where some finding maps to the labelled category |
| Localization | Share of contracts where a matching finding names the function containing a labelled line (in its title or `affected_functions`) |
| Precision (lower bound) | Correct categories ÷ all distinct categories claimed. SmartBugs labels one category per contract, but many contracts have other real bugs, so true precision is higher |
| Unparseable reports | The user would see an empty report. Counted as misses, not excluded |

## Results (dev, n=74, `openai/gpt-oss-20b`, full context)

| Recall | Localization | Localization when detected | Precision (lower bound) | Unparseable | Avg tokens | p50 latency |
|---|---|---|---|---|---|---|
| **0.568** | 0.554 | 0.976 | 0.339 | 0 | 1,949 | 13.2 s* |

\* Includes rate-limit backoff on the free tier.

| Category | Recall |
|---|---|
| reentrancy | 16/16 |
| access_control | 9/9 |
| arithmetic | 6/8 |
| bad_randomness | 2/4 |
| unchecked_low_level_calls | **9/26** |
| denial_of_service | 0/3 |
| time_manipulation | 0/3 |
| front_running | 0/2 |
| other | 0/2 |
| short_addresses | 0/1 |

## What the data says

- **Strong on the famous bug classes, weak on the rest.** Reentrancy and access control are perfect. Five categories score 0, but together they have only 11 contracts, so each one rests on 1–3 cases.
- **Unchecked low-level calls are the main weakness, and the failure is systematic.** Reading the misses showed the model reporting the unchecked `call` as *reentrancy*. Reentrancy is the most common wrong category (26 false claims). The live safety run hit the same weakness: every remaining unsafe case was on the unchecked-call contract.
- **When the model finds the bug, it names the right function** 97.6% of the time.
- **The cutoff bug.** With the old 3,000-character limit, 13 of 74 dev contracts (18%) and 10 of 69 test contracts had *every* labelled line past the cutoff. With full context the model found 6 of those 13. That's about 8 points of recall that were impossible under the old setting. The production default is now 24,000 characters (`MAX_CODE_CHARS` in `llm_service.py`); the full-context run averaged about 1,950 tokens per contract.
- **JSON reliability.** Before the output cap and JSON-mode fix, `gpt-oss-20b` returned unusable output on 2 of the first 3 contracts (stopped at 2,048 tokens). After the fix there were 0 unparseable reports in 74.

## Grader checks

- The mapper was checked by reading misses. The unchecked-call misses are real model misses, not mapper gaps. One borderline case ("Unsafe external call in Command", left unmapped) was not added to the rules, because changing the grader after seeing dev results would bias the test score.
- A unit test caught a localization bug: Solidity 0.4 fallbacks (`function() payable`) were attributed to the previous function. It was fixed, and the cached run was rescored with `--regrade` (no API calls): localization went from 0.541 to 0.554, and recall was unchanged.
- **Label quirks.** Some SmartBugs labels are debatable. For example, `wallet_04_confused_sign` is labelled `access_control`, while the model correctly reports an underflow. These count as misses.

## Not measured yet (blocked by the Groq free-tier daily token quota)

| Run | Status | Command to resume |
|---|---|---|
| dev, `llm_3k` vs `llm_24k` A/B on 20b | 10/74 of `llm_3k` done; the daily quota ran out | `GROQ_MODEL=openai/gpt-oss-20b python -m evals.detection.run_detection --split dev --config llm_3k` |
| dev on the production model `gpt-oss-120b` | 5/74 done | `python -m evals.detection.run_detection --split dev --config llm_24k` |
| **test split** (frozen, run once) | not run | `python -m evals.detection.run_detection --split test --config llm_24k --confirm-test` |
| With Slither and AST features | not run: these 0.4.x contracts need old `solc` versions installed per pragma | — |

Runs resume from cached per-contract results and stop cleanly when the daily quota is reached.

## Known leaks and limits

- Contract and file names sometimes describe the bug (`IntegerOverflowAdd`). They are not renamed.
- Many SmartBugs contracts are public and well known (SWC registry, Etherscan honeypots), so a model may have seen them during training. Recall on unseen contracts is probably lower.
- One run at temperature 0.1, so results can vary between runs.
