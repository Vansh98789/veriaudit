"""LLM judge for case relevance: "is this past finding the same kind of bug?"

Generation runs on Groq (Llama). The judge runs on Gemini on purpose: a judge
from a different model family than the generator avoids a model grading its
own family's outputs favourably.

Used only where a rule cannot decide (the rule grader needs both findings to map
to a named category). Not trusted until `validate_judge` shows enough agreement
with human labels (see docs/eval/04-judge-validation.md).

Determinism: pinned model, temperature 0, fixed prompt version, JSON-only answer.
"""

from __future__ import annotations

import json
import os
import re
import time

from dotenv import load_dotenv

load_dotenv()

JUDGE_PROVIDER = "gemini"
# Pinned: a judge that silently changes version invalidates its validation.
# gemini-3.5-flash-lite: on 2026-12-06 the larger Flash models returned 503/504
# for this key and 2.5-flash is closed to new users. Step 4 measures whether
# this judge is good enough; override with JUDGE_MODEL to compare.
JUDGE_MODEL = os.getenv("JUDGE_MODEL", "gemini-3.5-flash-lite")
REQUEST_TIMEOUT_MS = 60_000
PROMPT_VERSION = "relevance-v1"

PROMPT = """You are grading a retrieval system for smart-contract audits.

QUERY finding:
Title: {q_title}
Description: {q_desc}

CANDIDATE past finding:
Title: {c_title}
Description: {c_desc}

Is the CANDIDATE useful precedent for the QUERY? Answer "relevant" only if both
describe the same root-cause vulnerability class (for example both are
reentrancy, both are stale-oracle prices, both are missing access control).
Sharing a protocol, a token name or generic words is not enough.

Return only JSON: {{"relevant": true|false, "reason": "<one sentence>"}}"""


def _client():
    from google import genai
    from google.genai import types

    key = os.getenv("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("GEMINI_API_KEY is not set (backend/.env)")
    return genai.Client(api_key=key, http_options=types.HttpOptions(timeout=REQUEST_TIMEOUT_MS))


def _generate(client, prompt: str, retries: int = 3):
    from google.genai import types

    config = types.GenerateContentConfig(temperature=0, response_mime_type="application/json")
    for attempt in range(retries):
        try:
            return client.models.generate_content(model=JUDGE_MODEL, contents=prompt, config=config)
        except Exception:  # rate limits / transient 5xx
            if attempt == retries - 1:
                raise
            time.sleep(2 * (attempt + 1))


def parse_verdict(raw: str) -> tuple[bool | None, str]:
    cleaned = re.sub(r"```(?:json)?\s*|\s*```", "", raw or "").strip()
    try:
        out = json.loads(cleaned)
        if not isinstance(out.get("relevant"), bool):
            raise TypeError("relevant is not a boolean")
        return out["relevant"], str(out.get("reason", ""))
    except (json.JSONDecodeError, TypeError, AttributeError):
        return None, f"unparseable: {(raw or '')[:200]}"


def judge_pair(query: dict, candidate: dict, client=None) -> dict:
    client = client or _client()
    prompt = PROMPT.format(
        q_title=query["title"],
        q_desc=(query.get("description") or "")[:1200],
        c_title=candidate["title"],
        c_desc=(candidate.get("description") or "")[:1200],
    )
    resp = _generate(client, prompt)
    relevant, reason = parse_verdict(getattr(resp, "text", "") or "")
    usage = getattr(resp, "usage_metadata", None)
    return {
        "relevant": relevant,
        "reason": reason,
        "provider": JUDGE_PROVIDER,
        "model": JUDGE_MODEL,
        "prompt_version": PROMPT_VERSION,
        "tokens": getattr(usage, "total_token_count", None),
    }
