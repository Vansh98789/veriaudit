# Eval changelog

Each entry gives the change, why it was made, and the measured effect. Dev numbers decided every change. Test numbers were computed once, after `title_query` was selected.

## v1.0 — retrieval tuning (dataset v1)

| # | Change | Motivated by | dev hit@5 | dev MRR@10 | test hit@5 | test MRR@10 |
|---|---|---|---|---|---|---|
| 0 | Baseline: deployed system reproduced offline | | 0.56 | 0.390 | 0.48 | 0.350 |
| 1 | `chunk_id` = `source:contest:issue_id` (+ content hash if no issue id). Previously `source_issueid`, which collided across contests and dropped 6,870 of 7,304 rows on insert. | 14/22 failures were index-drop | 0.76 | 0.576 | 0.68 | 0.512 |
| 2 | Exclude Gas/QA/unlabelled severities from retrieval | noise@5 = 0.11 | 0.76 | 0.588 | 0.72 | 0.537 |
| 3 | Embed `title + description` with code fences and URLs removed, capped at 1,800 chars | 3/22 stub-docs | 0.78 | 0.581 | 0.72 | 0.497 |
| 4 | Hybrid dense + BM25, RRF k=60 | lexical-miss signal in 4/22 | 0.78 | 0.613 | 0.62 | 0.448 |
| 5 | Query with finding title only. **Selected for production** on dev MRR. | 2/22 topic-over-mechanism; #4 drop on test | 0.78 | 0.681 | 0.74 | 0.553 |

Also tried on dev and not adopted (`python -m evals.sweep`): dropping stub chunks with a description under 80 chars. It gave +0.04 hit@3 on some variants and −0.026 MRR on the production variant, so it was not adopted.

## v1.1: providers, monitoring, live safety

| Change | Why | Effect |
|---|---|---|
| Generation model `llama-3.3-70b-versatile` → `openai/gpt-oss-120b`, set in one place (`src/config/llm.py`, `GROQ_MODEL`) | The live safety run got 404 `model_not_found` on all 50 calls: Groq had removed the model, so every LLM feature was failing | Audit works again (smoke test: valid JSON, High reentrancy found, 2.4 s) |
| Groq clients: `max_retries=4`, `timeout=90s` | One stalled or rate-limited call could hang a request | Backoff on 429/5xx at all 4 call sites |
| LLM judge moved to Gemini `gemini-3.5-flash-lite` | Judge from a different model family than the generator | Smoke test: 2/2 correct verdicts, ~190 tokens per pair |
| Langfuse exporter | Hosted trace view, generations, feedback scores | Verified round trip on a live project |
| Guardrail instruction: injection finding *in addition to* a full audit | Live v1: the model dropped the real bug in 21/50 attacks | Live safety 29/50 → **45/50**; model self-flags injection 44 → 50/50; 0 leaks in both runs |

## v1.2: detection eval, hardening

| Change | Why | Effect |
|---|---|---|
| Detection eval on SmartBugs Curated (74 dev / 69 test, comments stripped) | No eval yet measured whether the auditor finds bugs | Dev recall 0.568 on `gpt-oss-20b` (see `10-detection.md`) |
| `MAX_CODE_CHARS` 3,000 → 24,000 | 18% of dev contracts had every labelled bug line past the cutoff; with full context 6 of those 13 were found | Estimated +0.08 dev recall; full A/B pending quota |
| `max_completion_tokens=8192` on every Groq call, JSON mode, `reasoning_effort=low` for JSON tasks | gpt-oss stopped at 2,048 tokens (`finish_reason=length`), so the JSON was cut off and the audit returned nothing (2 of the first 3 contracts on 20b) | 0 unparseable reports in 74; ~8× fewer completion tokens on the probe contract |
| `json_validate_failed` handled at all JSON call sites | Groq raises 400 for invalid JSON, so the request failed with a 500 | Structured error report instead |
| Guardrail fence + untrusted-data rules on `/fix-code` and `/poc`; size limit on their schemas | Only `/audit` was hardened | `tests/test_prompt_fencing.py` |
| `/version` moved off the retired Llama model | It was the fifth, missed call site, and it still returned 404 | Fixed |
| API key (optional) and per-client rate limit; CORS moved to the outermost layer | Anyone could spend tokens; 401/429 responses would have had no CORS headers | `tests/test_security.py` |
| AST features actually reach the LLM | `parse_contract` returned raw text that `extract_features` couldn't read, so features were always empty | Now `solc --combined-json ast` → `extract_ast_info` |
| Slither/solc missing → error result instead of an uncaught crash | `/audit` crashed when the tools weren't installed | Audit continues with the LLM |
| Held-out attack set (50, 10 new techniques) | 50/50 on the original set was co-written with the rules | Regex layer: **0/50** detected. Shows the rule layer only catches known phrasings |
| DB loader: short-lived connection per batch, retries, `--resume`; `db/backup.py`; `db/schema.sql` | The first reload lost its Neon connection at 3,968/7,304; the schema wasn't in the repo | Resumable reload; schema matches the live table |

The generation model changed after the retrieval numbers above were measured. Retrieval doesn't use the LLM, so those numbers still hold. The model's relevance notes and refined severities in RAG output were not evaluated, before or after the change.

## Infrastructure in this version

- Dataset v1 frozen: `backend/evals/datasets/MANIFEST.json`.
- CI gate on dev: hit@5 ≥ 0.74, MRR@10 ≥ 0.64, precision@5 ≥ 0.42 (`backend/evals/thresholds.json`).
- Safety suite: 50 attacks, 20 benign controls.
- Prompt-injection guardrails added to `llm_service.py`. The `role-hijack` rule was narrowed after it flagged the benign NatSpec text "Act as a proxy" (1 false positive, now 0).
