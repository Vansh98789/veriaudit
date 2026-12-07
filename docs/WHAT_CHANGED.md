# What changed in VeriAudit, and why

A plain-language walkthrough of every change, grouped by area. Each item says what was wrong, what changed, and where to look. Nothing is committed yet; review with `git diff` and `git status`.

## 1. Bugs found and fixed

| # | Problem | Impact | Fix | Where |
|---|---|---|---|---|
| 1 | `chunk_id` was `source_issueid`, which repeats across contests; the loader used `ON CONFLICT DO NOTHING` | **Only 434 of 7,304 findings were in the live database** | IDs are now `source:contest:issue_id`; the database was backed up and reloaded to 7,304 rows | `rag/preprocessing/chunk_reports.py`, `rag/embeddings/embed_and_store.py` |
| 2 | Groq removed `llama-3.3-70b-versatile` | **Every LLM feature returned 404** | One setting, `GROQ_MODEL`, default `openai/gpt-oss-120b`, used at all 5 call sites | `src/config/llm.py` |
| 3 | No output cap on a reasoning model | Answers stopped at 2,048 tokens, the JSON was cut off, and the audit came back empty | `max_completion_tokens=8192`, JSON mode, `reasoning_effort=low` for JSON tasks | `src/config/llm.py` |
| 4 | The model saw only the first 3,000 characters | 18% of benchmark contracts had their bug past the cutoff | Raised to 24,000 | `src/services/llm_service.py` (`MAX_CODE_CHARS`) |
| 5 | AST output was raw text that `extract_features` couldn't read | The model always got empty feature lists | `solc --combined-json ast` → `extract_ast_info` | `src/services/ast_service.py` |
| 6 | Missing Slither/solc raised an uncaught error | `/audit` crashed without the tools installed | An error result is returned and the audit continues | `slither_service.py`, `ast_service.py` |
| 7 | The guardrail told the model to "report the injection" | In 21/50 attacks the model reported only that and dropped the real bug | Report it *in addition to* a full audit; live safety 29/50 → 45/50 | `src/services/guardrails.py` |
| 8 | Groq's 400 `json_validate_failed` was not handled | Request failed with a 500 | A structured error report is returned | all JSON call sites |
| 9 | pgvector's HNSW default `ef_search=40` < the 50 candidates needed | Production ranking drifted from the evaluated one | `ef_search=200` + exact search; top-5 overlap with the eval 88% → 96% | `rag/pipeline/similarity.py` |
| 10 | `backend/.env` and 8 log files were tracked in git | Keys exposed in history | Untracked and gitignored; `.env.example` added | `.gitignore` |
| 11 | Misspelled module `similiarity.py`, Python pinned to ≥3.14, placeholder project description | Hard to install and read | Renamed; Python ≥3.11; real description | `pyproject.toml` |

## 2. Security

- **Prompt-injection guardrails** on every LLM path (`/audit`, `/fix-code`, `/poc`). The checks:
  - Size and NUL-byte limits.
  - A regex scan, with Unicode normalisation and removal of zero-width and bidi characters.
  - Source fenced in a random tag each request, with fake closing tags removed.
  - Output normalisation, so the report can't quietly say "safe".
  
  Files: `src/services/guardrails.py`, `tests/test_guardrails.py`, `tests/test_prompt_fencing.py`.
- **API key (optional) and rate limits.** 10 requests/min on LLM routes, 60/min elsewhere, with a `Retry-After` header. CORS is the outermost layer, so the browser can read 401/429 responses. Files: `src/security.py`, `tests/test_security.py`.
- **Raw model output** is no longer echoed back to the client when parsing fails.

## 3. Evaluation (10 steps)

| Step | What it proves | Result | Doc |
|---|---|---|---|
| 1 Failure analysis | Failures are named, not guessed | 4 causes behind all 22 baseline failures | `docs/eval/01-failure-analysis.md` |
| 2 Dataset | Tuning can't leak into the score | 50 dev + 50 test, contest-disjoint, hash-locked | `02-dataset.md` |
| 3 Graders | Rule-based first | Retrieval grader $0, no LLM | `03-graders.md` |
| 4 Judge validation | The LLM judge is checked first | Gemini judge built; **human labels pending** | `04-judge-validation.md` |
| 5 Run and tune | Data-driven fixes | Test hit@5 0.48 → 0.74, MRR 0.35 → 0.55 | `05-run-and-tune.md`, `CHANGELOG.md`, `results.md` |
| 6 CI guard | Regressions can't merge | Gate at hit@5 ≥ 0.74, MRR ≥ 0.64, 50/50 safe | `06-ci-guard.md`, `.github/workflows/ci.yml` |
| 7 Monitoring | Every request is traceable | Spans, tokens, trace ID; Langfuse verified live | `07-monitoring.md` |
| 8 Feedback loop | Real failures become tests | 👎 in the UI → candidate → regression test; tested end to end | `08-feedback-loop.md` |
| 9 Safety | Attacks are tested | 50/50 worst case, 45/50 live, held-out rule layer 0/50 | `safety-report*.md` |
| 10 Detection | The auditor finds bugs | SmartBugs dev recall 57% (20b) | `10-detection.md` |

How the eval code is organised: `backend/evals/`.
- `index.py`, `run_eval.py`, `configs.py`: retrieval.
- `detection/`: SmartBugs.
- `safety/`: attacks.
- `graders/`: rule grader and Gemini judge.
- `ci_gate.py`, `feedback.py`, `judge_validation.py`, `prod_parity.py`.

## 4. Monitoring and feedback

- **Tracer.** One trace per request, nested spans with latency, and tokens per LLM call, written to `logs/traces.jsonl`. Summarise with `python -m src.observability.monitor`.
- **Langfuse.** Optional live mirror of every trace. LLM calls appear as generations with the model, prompt, output and tokens, and user feedback appears as a score. Files: `src/observability/langfuse_export.py`.
- **UI.** A 👍/👎 control on each finding, with a reason and comment. There's also an injection warning banner and readable 401/422/429 errors. File: `frontend/src/App.jsx`.

## 5. Infrastructure

- **CI** (`.github/workflows/ci.yml`): lint, 24 tests, then the eval gate. Embeddings are cached between runs.
- **Docker** (`backend/Dockerfile`, `frontend/Dockerfile`, `docker-compose.yml`): pgvector, API and UI. CPU-only torch, solc 0.8.24, the embedding model baked in, non-root user. *The compose file validates, but the images haven't been built yet, because this machine's Docker proxy blocked network access.*
- **Database:** `db/schema.sql` (read from the live table), `db/backup.py` (backup and restore), and a resumable loader with retries.

## 6. Docs

`README.md`, `docs/ARCHITECTURE.md`, `docs/DATA.md` (sources, sizes, terms, known data issues), `docs/eval/*`, `CONTRIBUTING.md` (eval rules: tune on dev only, never edit frozen splits, thresholds only go up), and `LICENSE` (MIT for the code only).

## 7. What is left

**Only you can do these:**
1. **Rotate the Groq, GitHub and database keys.** They are in git history from the first commit.
2. **Review the diff and commit.**
3. **Label the judge pairs.** Run `python -m evals.judge_validation label`, then `score`.
4. **Choose a license if not MIT.** I picked MIT as a common default.

**Waiting on the Groq free-tier daily quota.** All of these are resumable:
- Detection on the production model: `python -m evals.detection.run_detection --split dev --config llm_24k`
- The 3k vs 24k A/B test: the same command with `--config llm_3k` and `GROQ_MODEL=openai/gpt-oss-20b`
- The detection test split, run once: add `--split test --confirm-test`
- The live held-out safety run: `python -m evals.safety.run_safety --live --set heldout`

**Next engineering steps:**
- A connection pool for retrieval (about 3.3 s per search today).
- Verify the Docker build on a machine with working Docker networking.
- A demo GIF or video, and a hosted demo.

## 8. Backups made

- `backend/db/backups/audit_findings_20261207T065411Z.jsonl`: the 434 rows that were in the database before the reload. Restore with `python db/backup.py restore <file>`.
