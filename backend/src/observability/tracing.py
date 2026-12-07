"""Minimal request tracing: one trace per HTTP request, nested spans with latency,
token usage per LLM call. Always written as JSON lines (no external service
needed), and mirrored live to Langfuse when its keys are set
(see langfuse_export.py).

    with span("slither"):
        run_slither(code)

    with span("groq.chat", kind="generation"):
        resp = client.chat.completions.create(...)
        record_llm_usage(resp, model=GROQ_MODEL, input=messages)

Traces go to $VERIAUDIT_TRACE_FILE (default backend/logs/traces.jsonl).
Summarise with:  python -m src.observability.monitor
"""

from __future__ import annotations

import json
import os
import threading
import time
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

from src.observability import langfuse_export as lfx

TRACE_FILE = Path(os.getenv("VERIAUDIT_TRACE_FILE", Path(__file__).resolve().parents[2] / "logs" / "traces.jsonl"))

_trace: ContextVar[dict | None] = ContextVar("trace", default=None)
_stack: ContextVar[tuple] = ContextVar("span_stack", default=())
# Parallel stack of Langfuse observations (None entries when Langfuse is off).
_lf_stack: ContextVar[tuple] = ContextVar("lf_stack", default=())
_lock = threading.Lock()


def current_trace_id() -> str | None:
    t = _trace.get()
    return t["trace_id"] if t else None


def start_trace(name: str, trace_id: str | None = None, **attrs) -> dict:
    # 32 hex chars: the W3C/OpenTelemetry trace-id format, so the same id is used in Langfuse.
    t = {
        "trace_id": trace_id or uuid.uuid4().hex,
        "name": name,
        "start": time.time(),
        "spans": [],
        "attrs": attrs,
    }
    _trace.set(t)
    _stack.set(())
    root = lfx.start_root(t["trace_id"], name, attrs)
    _lf_stack.set((root,))
    return t


def end_trace(status: str = "ok", **attrs) -> dict | None:
    t = _trace.get()
    if not t:
        return None
    t["duration_ms"] = round((time.time() - t["start"]) * 1000, 1)
    t["status"] = status
    t["attrs"].update(attrs)
    t["tokens"] = {
        "prompt": sum(s.get("tokens", {}).get("prompt", 0) for s in t["spans"]),
        "completion": sum(s.get("tokens", {}).get("completion", 0) for s in t["spans"]),
    }
    t["tokens"]["total"] = t["tokens"]["prompt"] + t["tokens"]["completion"]
    _write(t)
    root = _lf_stack.get()[0] if _lf_stack.get() else None
    lfx.end(
        root,
        error=None if status == "ok" else status,
        output={"status": status, "duration_ms": t["duration_ms"], "tokens": t["tokens"]},
        metadata=t["attrs"] or None,
    )
    _trace.set(None)
    _lf_stack.set(())
    return t


@contextmanager
def span(name: str, kind: str = "span", **attrs):
    t = _trace.get()
    if t is None:  # tracing is a no-op outside a request (e.g. scripts, tests)
        yield {}
        return
    parent = _stack.get()[-1] if _stack.get() else None
    s = {"span_id": uuid.uuid4().hex[:8], "parent": parent, "name": name, "attrs": attrs, "status": "ok"}
    lf_parent = _lf_stack.get()[-1] if _lf_stack.get() else None
    lf_obs = lfx.start_child(lf_parent, name, kind, attrs)
    s["_lf"] = lf_obs
    token = _stack.set(_stack.get() + (s["span_id"],))
    lf_token = _lf_stack.set(_lf_stack.get() + (lf_obs,))
    t0 = time.perf_counter()
    try:
        yield s
    except Exception as e:
        s["status"] = "error"
        s["error"] = f"{type(e).__name__}: {e}"[:300]
        raise
    finally:
        s["duration_ms"] = round((time.perf_counter() - t0) * 1000, 1)
        _stack.reset(token)
        _lf_stack.reset(lf_token)
        s.pop("_lf", None)
        lfx.end(lf_obs, error=s.get("error"), metadata=s["attrs"] or None)
        t["spans"].append(s)


def record_llm_usage(response, model: str, input=None) -> None:
    """Attach model, token usage, and (in Langfuse) prompt and output to the current span."""
    t = _trace.get()
    if t is None:
        return
    usage = getattr(response, "usage", None)
    tokens = {
        "prompt": int(getattr(usage, "prompt_tokens", 0) or 0),
        "completion": int(getattr(usage, "completion_tokens", 0) or 0),
    }
    sid = _stack.get()[-1] if _stack.get() else None
    # The current span has not finished yet, so record usage on a child marker span.
    t["spans"].append(
        {
            "span_id": uuid.uuid4().hex[:8],
            "parent": sid,
            "name": "llm.usage",
            "attrs": {"model": model},
            "tokens": tokens,
            "duration_ms": 0,
            "status": "ok",
        }
    )
    lf_obs = _lf_stack.get()[-1] if _lf_stack.get() else None
    if lf_obs is not None:
        try:
            output = response.choices[0].message.content
        except (AttributeError, IndexError):
            output = None
        lfx.safe(
            lf_obs.update,
            model=model,
            usage_details={"input": tokens["prompt"], "output": tokens["completion"]},
            input=input,
            output=output,
        )


def _write(t: dict) -> None:
    try:
        TRACE_FILE.parent.mkdir(parents=True, exist_ok=True)
        with _lock, open(TRACE_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(t, default=str) + "\n")
    except OSError:
        pass  # tracing must never break a request


def read_traces(limit: int | None = None) -> list[dict]:
    if not TRACE_FILE.exists():
        return []
    lines = TRACE_FILE.read_text(encoding="utf-8").splitlines()
    if limit:
        lines = lines[-limit:]
    return [json.loads(line) for line in lines if line.strip()]
