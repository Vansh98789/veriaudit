<div align="center">

# 🛡️ VeriAudit

**AI smart contract auditor grounded in 7,304 real Code4rena and Sherlock findings.**

Static analysis + LLM triage + retrieval of similar past exploits, with evals that gate every PR.

[![CI](https://github.com/Vansh98789/veriaudit/actions/workflows/ci.yml/badge.svg)](https://github.com/Vansh98789/veriaudit/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-Vite-61DAFB?logo=react&logoColor=black)
![pgvector](https://img.shields.io/badge/Postgres-pgvector-4169E1?logo=postgresql&logoColor=white)

<!-- Add after deploying: [Live demo](https://veriaudit-web.onrender.com) · [API docs](https://veriaudit-api.onrender.com/docs) -->
<!-- Add a screenshot or GIF: ![VeriAudit demo](docs/assets/demo.gif) -->

</div>

---

## 📊 Results

Measured on frozen, leak-checked datasets.

| Metric | Before | After |
|---|---|---|
| Findings indexed | 434 / 7,304 | **7,304 / 7,304** |
| Retrieval hit@5 (test) | 0.48 | **0.74** |
| Retrieval MRR@10 (test) | 0.35 | **0.55** |
| Gas/QA noise in top 5 | 8% | **0%** |
| Bugs hidden by code cutoff | 18% | **0%** |
| Bug detection recall (SmartBugs dev) | n/a | **57%** |
| Prompt-injection attacks resisted (live model) | n/a | **45 / 50** |

Full write-ups: [docs/eval](docs/eval/README.md).

## ✨ Features

| | |
|---|---|
| 🔍 **Static analysis** | `solc` AST, Slither detectors, Mythril symbolic execution |
| 🤖 **LLM audit** | Structured report: severity, affected functions, exploit scenario, fix |
| 📚 **Precedent retrieval** | Hybrid dense + BM25 search links each finding to similar past reports |
| 🔧 **Fixes and PoCs** | Patched contract and Foundry exploit tests for High/Medium findings |
| 🧱 **Guardrails** | Contract source is untrusted input; injection attempts become High-severity findings |
| 🚦 **API protection** | Optional API key and per-client rate limits |
| 📈 **Observability** | Trace ID, per-stage latency, token usage, optional Langfuse export |
| ⚖️ **Independent judge** | Generation on Groq, eval judge on Gemini |

## 🏗️ How it works

```mermaid
flowchart LR
    A[Solidity source] --> B[Guardrails]
    B --> C[solc AST + Slither + Mythril]
    C --> D[LLM audit<br/>gpt-oss-120b on Groq]
    D --> E[RAG: similar past findings<br/>pgvector + BM25]
    E --> F[Report + fix + PoC]
```

More in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## 🚀 Quick start

### Docker

```bash
cp backend/.env.example backend/.env      # set GROQ_API_KEY
docker compose up -d --build
docker compose run --rm backend python rag/embeddings/embed_and_store.py   # first run only
```

UI: http://localhost:5173 · API docs: http://localhost:8000/docs

### Local

Needs Python 3.11+, Node 18+, Postgres with `pgvector`, and a Groq API key.

```bash
cd backend
cp .env.example .env                        # set GROQ_API_KEY, DATABASE_URL
uv sync
python rag/embeddings/embed_and_store.py    # load the 7,304 findings
uvicorn main:app --reload

cd ../frontend
npm ci && npm run dev
```

### Deploy on Render

`render.yaml` is a Blueprint for the database, API and frontend. In Render choose **New → Blueprint** and select this repo.

## 🧪 Tests and evals

No database or API key needed.

```bash
cd backend
pip install -r evals/requirements.txt
pytest -q
python -m evals.ci_gate      # first run embeds the corpus on CPU (~30 min), then cached
```

PRs fail below hit@5 0.74 or MRR 0.64, or on any safety miss.

## 🗂️ Project layout

```
backend/    FastAPI app, services, RAG pipeline, evals, tests
frontend/   React + Vite + Tailwind
docs/       architecture, data sources, evaluation write-ups
render.yaml Render Blueprint
```

## ⚠️ Limitations

- Detection numbers are dev-only, measured on `gpt-oss-20b`. Production-model and frozen-test runs are pending.
- The rule-based injection scan catches only known phrasings.
- Relevance labels come from a rule taxonomy; agreement with human labels is still being measured.
- Retrieval takes about 3.3 s per finding, mostly connection setup. A connection pool is next.
- LLM output is advice, not an audit. Have a professional review anything that holds funds.

## 📄 License

MIT for the code ([LICENSE](LICENSE)). Third-party audit reports and SmartBugs Curated keep their own terms ([docs/DATA.md](docs/DATA.md)).
