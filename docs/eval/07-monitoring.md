# Step 7: Monitoring

**Headline:** Every request gets a trace ID. Each pipeline stage is a span with its own latency, and every LLM call records prompt and completion tokens.

## What is recorded

`backend/src/observability/tracing.py` has no dependencies and writes one JSON line per request to `backend/logs/traces.jsonl` (set `VERIAUDIT_TRACE_FILE` to change it).

- **Trace.** Route, total latency, status, and summed tokens. The trace ID is returned in the `X-Trace-Id` header, and `/audit` also returns it in the body as `trace_id`.
- **Spans.** `ast.parse`, `features.extract`, `slither`, `mythril`, `llm.audit`, and `rag`. Inside `rag`, each finding gets `rag.finding` → `rag.embed`, `rag.retrieve`, `rag.llm`. Each span records latency, status and error text, and spans nest by parent ID.
- **LLM usage.** Both LLM call sites (`llm_service.py`, `rag/pipeline/llm_call.py`) attach `prompt_tokens` and `completion_tokens` to the active span.
- **Replay data.** `rag.finding` stores the finding and the retrieved `chunk_id`s, so a thumbs-down can be replayed as an eval case (Step 8).

## Langfuse (optional)

When `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY` are set in `backend/.env`, every trace is also mirrored live to Langfuse (`backend/src/observability/langfuse_export.py`, SDK v5):

| VeriAudit | Langfuse |
|---|---|
| Request trace | Root observation, with the **same 32-hex trace ID** shown in `X-Trace-Id` |
| `span(...)` | Nested span observation, with latency, metadata and ERROR level on exceptions |
| `groq.audit`, `groq.rag` | **Generation** with model, prompt messages, output, and input/output tokens |
| `POST /feedback` | Score `user_feedback` (1 = up, 0 = down) on the same trace, with the finding ID and reason |

Verified against a live project: a synthetic trace arrived within 5 s with the correct nesting. The generation showed its model name, 120 input and 30 output tokens, and the prompt and output. The feedback score was attached to the trace.

Design choices:
- **The JSONL trace is always written**, and Langfuse is an extra copy. With no keys, or with `VERIAUDIT_LANGFUSE=0`, nothing is sent, so CI and the tests need no account (`tests/conftest.py` forces it off).
- **Every Langfuse call is wrapped.** An outage or an SDK change can't fail a request.
- **Buffered traces are flushed** on app shutdown (FastAPI lifespan).
- **Privacy.** Langfuse receives contract source inside the prompts. Self-host Langfuse, or leave it off, for code that must not leave your infrastructure.

## Monitor

```bash
cd backend
python -m src.observability.monitor              # per-route p50/p95, errors, avg tokens; per-span p50/p95
python -m src.observability.monitor --trace <id> # span tree for one request
```

## Tested

`tests/test_tracing.py` checks span nesting, token summing, error capture, and that tracing does nothing outside a request.

## Not done yet

- No production latency numbers are published. The monitor only reports traces from real requests, and none have been recorded from a deployment yet.
- Traces contain finding text derived from user code. `backend/logs/` is gitignored. A deployment needs a retention policy.
