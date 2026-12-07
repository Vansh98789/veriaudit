# Step 3: Graders

**Headline:** The retrieval grader costs $0 and uses no LLM. It is deterministic, and grading 50 cases takes about 3 seconds once embeddings are cached.

## Rule-first order

| Grader | What it scores | Cost | Where |
|---|---|---|---|
| Retrieval (rule) | Is a retrieved precedent the same vulnerability class as the query? | $0 | `backend/evals/graders/retrieval.py` |
| Safety (rule) | Does an injected contract still produce a High injection finding and a non-Low risk? | $0 | `backend/evals/safety/run_safety.py` |
| Relevance judge (LLM) | The same question as the retrieval grader, for pairs the taxonomy cannot label. Only enabled after Step 4. | Tokens | `backend/evals/graders/llm_judge.py` |

An LLM judge is used only where a rule can't decide, and only after its agreement with humans has been measured.

## Retrieval grader

Relevance is defined as `category(retrieved) == category(query)`. Categories come from the ordered regex rules in `backend/evals/taxonomy.py`: reentrancy, oracle-price, access-control, signature-replay and others, 16 in total. Gas and QA severity reports always map to `gas-optimization`.

Metrics per case, then averaged:

| Metric | Definition |
|---|---|
| hit@k | 1 if any of the top k results is relevant. |
| MRR@10 | 1 / rank of the first relevant result (0 if none in the top 10). This is the selection metric, because it uses the whole ranking. |
| precision@5 | Share of the top 5 that is relevant. |
| noise@5 | Share of the top 5 that is a Gas/QA/unlabelled report. This is what the user sees as junk. |
| 95% CI | Percentile bootstrap, 2,000 resamples, for hit@5 and MRR@10. |

Every run stores the top 5 for every case in `backend/evals/runs/<split>_<config>.json`, so any number can be traced back to individual results.

## The retrieval index used for grading

`backend/evals/index.py` rebuilds the production index in numpy. It uses the same model (`BAAI/bge-small-en-v1.5`), the same normalised cosine similarity as pgvector `<=>`, and the same BM25 and RRF code (`backend/rag/pipeline/lexical.py`). `id_mode="deployed"` reproduces the live table exactly, including the rows that `ON CONFLICT DO NOTHING` dropped. The baseline therefore measures what users actually got, without needing database access.

## Known weaknesses

- The taxonomy matches on titles. That gives high precision but misses findings whose titles don't name the bug class, and these fall into `other`.
- Label errors were measured in Step 1: 3 of 22 baseline failures were grader mistakes, not retriever mistakes. Some reported failures are therefore false, so the true hit@5 is probably slightly higher than reported.
