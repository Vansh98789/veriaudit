"""Single place for generation settings, so a provider change is a one-line edit.

GROQ_MODEL
    On 2026-12-06 Groq returned 404 model_not_found for `llama-3.3-70b-versatile`.
    `openai/gpt-oss-120b` is the largest chat model available to this key.

MAX_COMPLETION_TOKENS
    gpt-oss is a reasoning model. With no cap set, completions stopped at 2,048
    tokens (finish_reason=length): reasoning used up the budget, the JSON
    report was cut off, and the audit returned nothing. 8,192 leaves room for
    reasoning plus a full report or fixed contract.

REASONING_EFFORT
    "low" for structured JSON tasks (audit, RAG notes, version compare). On a
    failing contract it gave valid JSON with 575 completion tokens in 0.9 s, against
    4,484 tokens in 5.2 s at the default effort. Its effect on detection quality
    is measured in docs/eval/10-detection.md. Raise with GROQ_REASONING_EFFORT.
"""

import os

from dotenv import load_dotenv

load_dotenv()

GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
MAX_COMPLETION_TOKENS = int(os.getenv("GROQ_MAX_COMPLETION_TOKENS", "8192"))
REASONING_EFFORT = os.getenv("GROQ_REASONING_EFFORT", "low")


def json_task_params() -> dict:
    """Extra parameters for calls that must return a JSON object."""
    params = {"max_completion_tokens": MAX_COMPLETION_TOKENS, "response_format": {"type": "json_object"}}
    if GROQ_MODEL.startswith("openai/gpt-oss"):
        params["reasoning_effort"] = REASONING_EFFORT
    return params


def long_output_params() -> dict:
    """Extra parameters for calls that return long free text (fixed contracts, PoC tests)."""
    return {"max_completion_tokens": MAX_COMPLETION_TOKENS}
