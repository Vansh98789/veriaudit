# VeriAudit

AI-assisted smart contract auditor. It combines Slither and Mythril static analysis with LLM triage, and grounds every finding in similar real findings retrieved from 7,304 past Code4rena and Sherlock audit reports.

Bug detection, retrieval quality and prompt-injection safety are measured on frozen, leak-checked datasets, and the CI gate blocks regressions.

| | Before | After |
|---|---|---|
| Chunks actually indexed (live database) | 434 / 7,304 | **7,304 / 7,304** |
| Retrieval, test hit@5 (relevant precedent in the top 5) | 0.48 | **0.74** |
| Retrieval, test MRR@10 | 0.35 | **0.55** |
| Junk (Gas/QA) in the top 5 | 8% | **0%** |
| Contracts whose bug was hidden by the code cutoff | 18% (3k chars) | **0%** (24k chars) |
| Bug detection, SmartBugs Curated dev recall | not measured | **57%** (reentrancy 16/16, access control 9/9) |
| Injection attacks where the real model still reports the hidden bug | not tested | **45 / 50** (0 prompt leaks) |

Details: [docs/eval/README.md](docs/eval/README.md).

## What it does

1. **Static analysis.** `solc` AST features, Slither detectors, and Mythril symbolic execution (in Docker).
2. **LLM audit.** `openai/gpt-oss-120b` on Groq (set with `GROQ_MODEL`) turns the source and tool output into a structured report with severity, affected functions, exploit scenario and recommendation.
3. **Precedent retrieval (RAG).** For each finding, hybrid dense + BM25 search finds similar past findings with links to the original reports. The LLM marks which precedents are relevant and refines the severity.
4. **Fixes and PoCs.** It generates a patched contract (`/fix-code`) and Foundry exploit tests for High and Medium findings (`/poc`).
5. **Guardrails.** Contract source is treated as untrusted input on every LLM path. Text that tries to instruct the auditor becomes a High-severity finding and a warning banner in the UI.
6. **API protection.** Optional API key and per-client rate limits on the expensive routes.
7. **Observability.** Every request has a trace ID, per-stage latency and per-call token usage, written locally and optionally mirrored to **Langfuse**. A 👎 in the UI becomes a Langfuse score and a candidate regression test.
8. **Independent judge.** Generation runs on Groq; the eval's LLM judge runs on Gemini, so a model never grades its own family's outputs.

Architecture and design trade-offs: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Data sources and terms: [docs/DATA.md](docs/DATA.md).

## Evaluation

| Step | Headline |
|---|---|
| [1 Failure analysis](docs/eval/01-failure-analysis.md) | 4 root causes behind all 22 baseline failures. The largest: 94% of the corpus was never indexed because of a `chunk_id` collision. |
| [2 Dataset](docs/eval/02-dataset.md) | 50 dev + 50 frozen test, no contest in both, SHA-256 locked |
| [3 Graders](docs/eval/03-graders.md) | Rule-based retrieval grader: $0, no LLM |
| [4 Judge validation](docs/eval/04-judge-validation.md) | Gemini judge disabled until ≥ 85% human agreement (labelling pending) |
| [5 Run and tune](docs/eval/05-run-and-tune.md) | One lever per root cause; test hit@5 0.48 → 0.74; production matches the eval ranking (96% top-5 overlap) |
| [6 CI guard](docs/eval/06-ci-guard.md) | PRs fail below hit@5 0.74 / MRR 0.64 or on any safety miss |
| [7 Monitoring](docs/eval/07-monitoring.md) | Span latency and tokens per request, Langfuse generations |
| [8 Feedback loop](docs/eval/08-feedback-loop.md) | 👎 in the UI → candidate → regression test |
| [9 Safety](docs/eval/safety-report.md) | Guardrail 50/50 under a compromised model; [live model](docs/eval/safety-report-live.md) 45/50; [held-out attacks](docs/eval/safety-report-heldout.md): rule layer 0/50 |
| [10 Detection](docs/eval/10-detection.md) | SmartBugs Curated dev recall 57%; unchecked low-level calls are the weak spot (9/26) |

## Quick start

### Docker

```bash
cp backend/.env.example backend/.env      # set GROQ_API_KEY
docker compose up -d --build
docker compose run --rm backend python rag/embeddings/embed_and_store.py   # first run: load the findings
# UI: http://localhost:5173   API docs: http://localhost:8000/docs
```

The compose file validates, but the images haven't been built on the development machine yet (its Docker proxy blocked network access). Report problems as issues.

### Local

Requirements: Python 3.11+, Node 18+, Postgres with `pgvector` (`backend/db/schema.sql`), a Groq API key. Optional: Docker (Mythril), a Gemini key (eval judge), Langfuse keys (monitoring).

```bash
cd backend
cp .env.example .env            # fill GROQ_API_KEY, DATABASE_URL
uv sync
python rag/embeddings/embed_and_store.py   # load the 7,304 findings
uvicorn main:app --reload       # http://localhost:8000/docs

cd ../frontend
npm ci
npm run dev                     # http://localhost:5173
```

### Tests and evals (no database or API key needed)

```bash
cd backend
pip install -r evals/requirements.txt
pytest -q                       # 24 tests
python -m evals.ci_gate         # first run embeds the corpus on CPU (~30 min), then cached
```

## Repository layout

```
backend/
  main.py                  FastAPI app, guard + tracing middleware
  src/config/llm.py        model and generation settings
  src/security.py          API key, rate limit
  src/services/            static analysis, LLM audit, fix, PoC, guardrails
  src/observability/       tracer, monitor CLI, Langfuse exporter
  rag/                     scrapers, preprocessing, embeddings, retrieval pipeline
  db/                      schema, backup/restore
  evals/                   retrieval, detection, safety, judge, CI gate, feedback
  tests/                   pytest
frontend/                  React + Vite + Tailwind
docs/                      architecture, data, evaluation write-ups
```

## Limitations

- **Detection numbers are dev-only, on `gpt-oss-20b`.** The production-model and frozen-test runs are waiting on the Groq free-tier daily quota (commands in `docs/eval/10-detection.md`).
- **The rule-based injection scan only catches known phrasings** (0/50 on held-out attacks). The live held-out run is pending.
- **The relevance labels come from a rule taxonomy.** Their agreement with human labels is still being measured (Step 4).
- **Retrieval takes about 3.3 s per finding**, mostly connection setup to the hosted database; a connection pool is the next fix.
- **LLM output is advice, not an audit.** Have a professional review anything that holds funds.

## License

MIT for the code ([LICENSE](LICENSE)). Third-party audit reports and SmartBugs Curated keep their own terms ([docs/DATA.md](docs/DATA.md)).
