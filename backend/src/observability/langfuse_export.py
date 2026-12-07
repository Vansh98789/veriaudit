"""Optional Langfuse exporter for the in-house tracer.

Enabled only when LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY are set and
VERIAUDIT_LANGFUSE is not "0". Every call is wrapped so a Langfuse outage or
SDK change can never fail a request; the JSONL trace is always written.

Mapping (Langfuse SDK v5, OpenTelemetry based):
  trace            -> root observation (as_type="span"), same 32-hex trace id
  span(...)        -> child observation, nested by explicit parent
  span(kind="generation") + record_llm_usage -> generation with model, tokens, input, output
  /feedback        -> score "user_feedback" on the trace (1 = up, 0 = down)
"""

from __future__ import annotations

import logging
import os
import threading

log = logging.getLogger(__name__)

_lock = threading.Lock()
_client = None
_checked = False


def get_client():
    """Return a Langfuse client, or None if disabled or unavailable."""
    global _client, _checked
    if _checked:
        return _client
    with _lock:
        if _checked:
            return _client
        _checked = True
        try:
            from dotenv import load_dotenv

            load_dotenv()
        except ImportError:
            pass
        if os.getenv("VERIAUDIT_LANGFUSE", "1") == "0":
            return None
        if not (os.getenv("LANGFUSE_PUBLIC_KEY") and os.getenv("LANGFUSE_SECRET_KEY")):
            return None
        try:
            from langfuse import Langfuse

            _client = Langfuse(
                public_key=os.environ["LANGFUSE_PUBLIC_KEY"],
                secret_key=os.environ["LANGFUSE_SECRET_KEY"],
                host=os.getenv("LANGFUSE_HOST") or None,
                environment=os.getenv("VERIAUDIT_ENV", "development"),
            )
        except Exception as e:  # SDK missing or misconfigured: run without it
            log.warning("Langfuse disabled: %s", e)
            _client = None
        return _client


def safe(fn, *args, **kwargs):
    """Call a Langfuse function; swallow and log any error."""
    try:
        return fn(*args, **kwargs)
    except Exception as e:
        log.debug("Langfuse call failed: %s", e)
        return None


def start_root(trace_id: str, name: str, attrs: dict):
    lf = get_client()
    if lf is None:
        return None
    return safe(lf.start_observation, trace_context={"trace_id": trace_id}, name=name, as_type="span", metadata=attrs)


def start_child(parent, name: str, kind: str, attrs: dict):
    if parent is None:
        return None
    as_type = "generation" if kind == "generation" else "span"
    return safe(parent.start_observation, name=name, as_type=as_type, metadata=attrs or None)


def end(obs, error: str | None = None, **update):
    if obs is None:
        return
    if error:
        update.update(level="ERROR", status_message=error)
    if update:
        safe(obs.update, **update)
    safe(obs.end)


def score_feedback(trace_id: str, finding_id: str, rating: str, reason: str, comment: str) -> None:
    lf = get_client()
    if lf is None:
        return
    safe(
        lf.create_score,
        name="user_feedback",
        value=1 if rating == "up" else 0,
        data_type="NUMERIC",
        trace_id=trace_id,
        comment=f"{finding_id} [{reason}] {comment}".strip(),
        metadata={"finding_id": finding_id, "reason": reason},
    )


def flush() -> None:
    lf = get_client()
    if lf is not None:
        safe(lf.flush)
