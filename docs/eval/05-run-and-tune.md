# Step 5: Run and tune

**Headline:** Test hit@5 rose from **0.48 to 0.74** and MRR@10 from **0.35 to 0.55** (dev: 0.56 → 0.78, 0.39 → 0.68). Each lever targets a cause named in Step 1, and each was added one at a time.

Full tables with confidence intervals: [results.md](results.md). Per-change history: [CHANGELOG.md](CHANGELOG.md).

## Method

1. Each root cause from Step 1 becomes one lever, applied on top of the previous config (`backend/evals/configs.py`). Any change in score then has a single cause.
2. Levers are compared on **dev only** (`python -m evals.run_eval --split dev`, `python -m evals.sweep`).
3. The selection metric is **MRR@10**, declared before the test run. Differences in hit@5 between the last four configs were 1 case (0.02), which is too small to choose on.
4. The production config was chosen on dev, then every config was run **once** on the frozen test split. The 6 test runs are in `backend/evals/runs/test_runs.log`.

## Results

| Config | Lever added | Step 1 cause | dev hit@5 | dev MRR | test hit@5 | test MRR |
|---|---|---|---|---|---|---|
| `baseline` | (deployed system) | | 0.56 | 0.390 | 0.48 | 0.350 |
| `fix_ids` | unique `chunk_id` → 7,304 of 7,304 chunks indexed (was 434) | index-drop | 0.76 | 0.576 | 0.68 | 0.512 |
| `filter_noise` | exclude Gas/QA/unlabelled reports | noise in the top 5 | 0.76 | 0.588 | 0.72 | 0.537 |
| `clean_views` | embed title + cleaned description | stub-docs | 0.78 | 0.581 | 0.72 | 0.497 |
| `hybrid` | dense + BM25 with RRF | lexical-miss | 0.78 | 0.613 | 0.62 | 0.448 |
| **`title_query`** | query with the finding title only | topic-over-mechanism | 0.78 | **0.681** | **0.74** | **0.553** |

## What the data says

- **The biggest gain came from fixing a data bug.** Only 434 of the 7,304 chunks were in the live index. Fixing the IDs alone added +0.20 hit@5 on both splits.
- **The noise filter removed junk without hurting recall.** noise@5 fell from 0.10–0.11 to 0.00, and hit@3 improved on both splits.
- **`clean_views` and `hybrid` did not hold up on test.** With long descriptions as queries, hybrid improved dev MRR (0.588 → 0.613) but dropped test hit@5 to 0.62. BM25 over long LLM-style descriptions picks up subject words (token names, "fees", "pool") and ranks by them. This matches the topic-over-mechanism cause from Step 1.
- **A short query fixes this.** A finding title usually names the mechanism ("Reentrancy in withdraw", "Stale Chainlink price"). Querying with the title makes both dense and BM25 match on the bug class, and `title_query` is the best config on both splits.
- **The improvement is outside the noise.** On test, the baseline hit@5 CI is [0.34, 0.62] and production is [0.62, 0.86]. The intervals only touch at the edge. Gaps between neighbouring configs are within noise and are not claimed as wins.

## What was not done

- **No reranker or new embedding model.** Both are reasonable next steps. Each needs its own dev comparison before it is adopted.
- **The taxonomy was not changed to fix the label errors.** It defines the frozen test labels. Changing it requires a new dataset version (`v2`) with a new manifest and new test runs, and the `v1` numbers must be kept for comparison.

## Reproduce

```bash
cd backend
python -m evals.run_eval --split dev --configs baseline fix_ids filter_noise clean_views hybrid title_query
python -m evals.report     # regenerates docs/eval/results.md
```

The first run embeds the corpus on CPU, about 15 minutes per document view on a laptop. The result is cached in `backend/evals/.cache/`, and later runs take seconds.

## Production change

`backend/rag/pipeline/similarity.py` and `rag_pipeline.py` now implement `title_query`, using the BM25/RRF code shared with the eval. `rag/embeddings/embed_and_store.py` embeds the `title_desc` view and upserts instead of skipping existing rows.

**Deployed on 2026-12-07.** The live table was backed up (`db/backup.py`, 434 rows) and reloaded to **7,304 of 7,304 rows**. The first attempt lost its Neon connection at 3,968 rows; the loader now uses a short-lived connection per batch with retries and `--resume`.

**Parity check** (`python -m evals.prod_parity`): for 10 dev queries, production retrieval against the live database and the offline eval index return **96% the same top-5 documents**, with 6 of 10 lists identical. The differences are order swaps between near-equal scores, caused by small floating-point differences between Postgres and numpy. Raising `hnsw.ef_search` from 40 to 200 fixed a real gap (88% → 96% overlap): the default 40 returned fewer than the 50 candidates RRF expects. Exact search gave the same 96%.

**Latency note.** Each retrieval takes about 3.3 s, almost all of it opening a new TLS connection to Neon (ap region) per search. A connection pool (`psycopg_pool`) is the next fix.

```bash
python db/backup.py backup                          # always first
python rag/embeddings/embed_and_store.py --reset    # deletes and reloads audit_findings
python rag/embeddings/embed_and_store.py --resume   # continue if interrupted
python -m evals.prod_parity                         # production vs eval ranking
```
