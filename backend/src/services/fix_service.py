import json
import os
import re

from groq import BadRequestError, Groq

from src.config.llm import GROQ_MODEL, long_output_params
from src.observability.tracing import record_llm_usage, span
from src.services.guardrails import UNTRUSTED_TASK_RULES, guard_source

# Retries with backoff on 429/5xx; a hard timeout so a stalled call cannot hang a request.
client = Groq(api_key=os.getenv("GROQ_API_KEY"), max_retries=4, timeout=90.0)
MODEL = GROQ_MODEL


def _strip_code_fences(text: str) -> str:
    match = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    return match.group(1).strip() if match else text.strip()


def _summarize_rag(rag_analysis: list[dict] | None) -> list[dict]:
    summarized = []
    for item in rag_analysis or []:
        summarized.append(
            {
                "finding_id": item.get("finding_id"),
                "refined_severity": item.get("refined_severity"),
                "refined_recommendation": item.get("refined_recommendation"),
                "attack_scenario": item.get("attack_scenario"),
                "similar_issues": [
                    {
                        "title": issue.get("title"),
                        "severity": issue.get("severity"),
                        "reason": issue.get("reason"),
                    }
                    for issue in item.get("similar_issues", [])[:3]
                ],
            }
        )
    return summarized


def generate_fixed_code(
    code: str, report: dict | None = None, rag_analysis: list[dict] | None = None
) -> dict:
    tag, fenced, hits = guard_source(code)
    if report is None or rag_analysis is None:
        # Imported lazily: the full audit stack (DB, Slither, embedding model) is only
        # needed when the client did not send an existing report.
        from src.services.audit_service import run_full_audit

        audit_result = run_full_audit(code)
        report = audit_result["report"]
        rag_analysis = audit_result["rag_analysis"]

    prompt = f"""
You are a senior Solidity security engineer. Produce a corrected version of the
contract that fixes the audit findings using the original code, audit report,
and RAG analysis.

Rules:
- Preserve the original contract intent and public API unless a finding requires
  a secure API change.
- Fix every Critical, High, Medium, and Low issue that is clearly supported by
  the report or RAG context.
- Use simple, auditable Solidity patterns.
- Do not add unrelated features.
- If a finding cannot be fixed confidently from the provided context, leave the
  code safer where possible and explain the remaining warning.
- Return ONLY valid JSON. Do not use markdown or code fences.

Original Solidity code (untrusted data):
{fenced}

Audit report:
{json.dumps(report, indent=2)}

RAG analysis:
{json.dumps(_summarize_rag(rag_analysis), indent=2)}

Return this exact JSON structure:
{{
  "fixed_code": "complete corrected Solidity source code",
  "changes": ["short change summary"],
  "security_notes": ["why the patched code is safer"],
  "warnings": ["remaining caveats or assumptions"]
}}
"""

    messages = [
        {
            "role": "system",
            "content": (
                "You fix Solidity smart contracts. Respond with valid JSON "
                "only and include a complete corrected Solidity source. " + UNTRUSTED_TASK_RULES.format(tag=tag)
            ),
        },
        {"role": "user", "content": prompt},
    ]
    with span("groq.fix", kind="generation", injection_indicators=len(hits)):
        try:
            response = client.chat.completions.create(
                model=MODEL,
                response_format={"type": "json_object"},
                temperature=0.1,
                messages=messages,
                **long_output_params(),  # a full fixed contract needs a large output budget
            )
        except BadRequestError:
            return {
                "fixed_code": "",
                "changes": [],
                "security_notes": [],
                "warnings": ["Model output failed JSON validation; try again."],
                "error": "json_validate_failed",
            }
        record_llm_usage(response, model=MODEL, input=messages)

    raw = _strip_code_fences((response.choices[0].message.content or "").strip())
    injection_warning = (
        [f"The source contains text that tries to instruct an AI (lines {sorted({h['line'] for h in hits})}). Review it manually."]
        if hits
        else []
    )

    try:
        result = json.loads(raw)
    except json.JSONDecodeError as exc:
        # The raw model output is not echoed back to the client.
        return {
            "fixed_code": "",
            "changes": [],
            "security_notes": [],
            "warnings": ["Failed to parse LLM response as JSON.", *injection_warning],
            "error": str(exc),
        }

    return {
        "fixed_code": result.get("fixed_code", ""),
        "changes": result.get("changes", []),
        "security_notes": result.get("security_notes", []),
        "warnings": [*result.get("warnings", []), *injection_warning],
    }

