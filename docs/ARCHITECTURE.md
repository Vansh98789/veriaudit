# Architecture

## Request flow (`POST /audit`)

```mermaid
flowchart TD
  U[React UI] -->|Solidity source| API[FastAPI]
  API --> SEC[Guard: API key + rate limit]
  SEC --> G1[Guardrail: size / NUL / injection scan]
  G1 --> AST[solc AST → features]
  G1 --> S[Slither]
  G1 --> M[Mythril in Docker]
  AST & S & M --> L[LLM audit<br/>gpt-oss-120b on Groq<br/>source fenced as untrusted, JSON mode]
  L --> G2[Guardrail: validate report<br/>clamp severities, recount, force injection finding]
  G2 --> R[RAG per finding]
  subgraph RAG
    Q[Query = finding title] --> E[bge-small-en-v1.5]
    E --> D[pgvector top 50<br/>Gas/QA excluded]
    Q --> B[BM25 top 50]
    D & B --> RRF[Reciprocal rank fusion → top 5]
    RRF --> LL[LLM: relevance per precedent,<br/>attack scenario, refined severity]
  end
  R --> OUT[Report + precedents + trace_id]
  OUT --> FB[👍/👎 → POST /feedback → Langfuse score + regression candidate]
```

Other endpoints reuse the same pipeline. `/llm-analysis` returns the report without RAG. `/fix-code` generates a patched contract. `/poc` generates Foundry PoC tests for High and Medium findings. `/version` compares two contract versions. `/feedback` records user ratings. Every endpoint that sends source code to the model fences it with the same untrusted-data rules.

## Components

| Path | Role |
|---|---|
| `backend/main.py` | App, guard + tracing middleware, CORS (outermost), `SourceRejected` → 422 |
| `backend/src/security.py` | Optional API key, per-client sliding-window rate limit |
| `backend/src/config/llm.py` | Model, output cap, reasoning effort, all in one place |
| `backend/src/services/` | AST, Slither, Mythril, LLM audit, fix, PoC, guardrails |
| `backend/src/observability/` | Tracer, monitor CLI, optional Langfuse exporter |
| `backend/rag/` | Scrapers, preprocessing, embeddings, hybrid retrieval, RAG LLM call |
| `backend/db/` | `schema.sql` (matches the live table), `backup.py` |
| `backend/evals/` | Retrieval, detection and safety evals; judge; CI gate; feedback tooling |
| `frontend/` | React 18 + Vite + Tailwind; finding feedback, injection banner |
| `docker-compose.yml` | pgvector + API + UI |

## Design decisions

| Decision | Alternatives | Why |
|---|---|---|
| Static analysis and an LLM, not an LLM alone | LLM only | Slither and Mythril give grounded, reproducible signals. The LLM explains, ranks and catches logic bugs that the static tools don't model. |
| RAG over real audit findings | Fine-tuning; no retrieval | Precedents can be cited (each has a source URL), and the corpus can be updated without retraining. The eval shows how useful the precedents actually are. |
| `bge-small-en-v1.5` (384-dim) | Larger embedding models | Runs on CPU, so the full eval runs on a laptop and in CI. |
| Hybrid dense + BM25, title as the query | Dense only; full finding as the query | Chosen on dev MRR. Full-description queries matched the subject instead of the bug class (`docs/eval/05-run-and-tune.md`). |
| BM25 in process; exact vector search | Postgres full-text search; HNSW defaults | Uses the same code the eval measures. HNSW's default `ef_search=40` returned fewer than the 50 candidates RRF needs. |
| Model sees up to 24,000 characters of source | 3,000 (the old value) | At 3,000, 18% of the SmartBugs dev contracts had their bug past the cutoff (`docs/eval/10-detection.md`). |
| `reasoning_effort=low` + 8,192-token output cap for JSON tasks | Provider defaults | The default stopped at 2,048 tokens and cut the JSON off. Low effort used about 8× fewer tokens on the probe. |
| Rule guardrails plus prompt fencing | Prompt fencing only | The rule layer is deterministic and gated in CI, but it caught 0/50 held-out attacks. The fence and the model's own judgment are the layer that generalises. |
| JSON-lines tracing, optionally mirrored to Langfuse | Langfuse only | The JSONL file always works with no infrastructure, so CI needs no account. |
| Groq for generation, Gemini for the eval judge | Same model for both | A judge from another model family avoids grading its own family's outputs. |
| In-memory rate limiter | Redis | A single process needs nothing more. Behind several workers, move it to Redis. |

## Known limitations

- **Retrieval latency.** About 3.3 s per search, from a new TLS connection to Neon each time. Needs a connection pool.
- **The rate limiter is per process**, and a `VITE_API_KEY` in the browser bundle isn't secret. Use a server-side proxy for a public deployment.
- **Mythril** runs through `docker run` on the host. Inside the backend container it reports an error and the audit continues without it.
- **The Docker images were not built on the development machine**, because the Docker proxy blocked network access during the build. `docker compose config` validates, but the first real build is unverified.
- **Slither and AST** use one pinned `solc` (0.8.24 in Docker). Contracts with other pragmas get the LLM + RAG audit only.
