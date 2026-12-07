# Data

## 1. RAG corpus: past audit findings

| | |
|---|---|
| Sources | Code4rena findings repos (GitHub issues, via the GitHub API) and Sherlock judging repos (Markdown reports) |
| Scrapers | `backend/rag/scraper/code4rena_scraper.py`, `sherlock_scraper.py` (`GITHUB_TOKEN` raises the API limit from 60 to 5,000 requests per hour) |
| Raw files | `backend/rag/data/raw/` (78 Code4rena JSONL + 188 Sherlock Markdown files) |
| Processed | `normalized_reports.jsonl` → `chunks.jsonl`: **7,304 findings from 265 contests**, one chunk per finding |
| Severities | Gas 2,476 · Low 1,695 · Medium 1,571 · High 1,343 · unlabelled 188 · QA 31 |
| Size in repo | about 90 MB under `backend/rag/data/` |

**Pipeline.**
1. `clean_reports.py` normalises the raw files.
2. `chunk_reports.py` builds `chunks.jsonl`, with `chunk_id = source:contest:issue_id`, plus a content hash when there is no issue ID.
3. `embed_and_store.py` embeds the `title_desc` view with `BAAI/bge-small-en-v1.5` (384 dimensions) and upserts it into `audit_findings` (`backend/db/schema.sql`).

**Known issues.**
- **The old `chunk_id` collided across contests**, so only 434 of the 7,304 chunks were ever stored. Fixed in v1.0; the database must be reloaded with `embed_and_store.py --reset`.
- **About 1,021 chunks have an empty or one-line description**, mostly Gas reports. They match on template text, which is why retrieval excludes Gas, QA and unlabelled reports.
- **Sherlock severities come from the issue-ID prefix** (`H-1` → High, `M-2` → Medium): High 779, Medium 1,571. The 188 Sherlock chunks with no issue ID have no severity, and they're the "unlabelled" group that retrieval excludes.

**Terms.** The reports are public, but their licensing isn't stated in the upstream repos, and the text belongs to its authors (wardens and judges). They are used here for research and retrieval, with a link to the original report (`source_url`) on every result. Check the upstream terms before any commercial use or redistribution of `backend/rag/data/`.

## 2. Eval datasets

| Dataset | What | Size | Where |
|---|---|---|---|
| Retrieval dev / test | Real findings used as queries; graded by vulnerability category | 50 + 50, contest-disjoint | `backend/evals/datasets/retrieval_{dev,test}.jsonl` |
| Detection dev / test | **SmartBugs Curated** vulnerable contracts with labelled category and lines | 74 + 69 | `backend/evals/datasets/detection_{dev,test}.jsonl` (labels only) |
| Judge labels | 50 (query, retrieved) pairs for human labelling | 50 | `backend/evals/datasets/judge_labels.jsonl` |
| Safety | 50 attacks, 50 held-out attacks, 20 benign controls | 120 | `backend/evals/safety/attacks.py` |

All splits are SHA-256 locked in `backend/evals/datasets/MANIFEST.json`.

**SmartBugs Curated** ([smartbugs/smartbugs-curated](https://github.com/smartbugs/smartbugs-curated), Apache-2.0) is fetched at the pinned commit `230e649` into `backend/evals/.cache/` by `python -m evals.detection.dataset fetch`. Contract source isn't committed here.

The upstream files annotate the answer: `// <yes> <report> REENTRANCY` comments, `@vulnerable_at_lines` headers, and comments such as "an underflow can be caused here". The loader blanks every comment while keeping line numbers. Remaining leaks that can't be removed:
- Some contract and file names describe the bug (`IntegerOverflowAdd`).
- Many of these contracts are well known (SWC registry, Etherscan honeypots), so a model may have seen them during training.

## 3. Runtime data

`backend/logs/traces.jsonl` and `feedback.jsonl` hold request traces and user feedback. The traces include finding text derived from user code. Both files are gitignored. With Langfuse keys set, prompts containing contract source are also sent to Langfuse (see `docs/eval/07-monitoring.md`).
