import json
import os
import re

from groq import Groq

from src.services.audit_service import run_full_audit

client = Groq(api_key=os.getenv("GROQ_API_KEY"))
MODEL = "llama-3.3-70b-versatile"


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
    if report is None or rag_analysis is None:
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

Original Solidity code:
```solidity
{code}
```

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

    response = client.chat.completions.create(
        model=MODEL,
        response_format={"type": "json_object"},
        temperature=0.1,
        messages=[
            {
                "role": "system",
                "content": (
                    "You fix Solidity smart contracts. Respond with valid JSON "
                    "only and include a complete corrected Solidity source."
                ),
            },
            {"role": "user", "content": prompt},
        ],
    )

    raw = _strip_code_fences(response.choices[0].message.content.strip())

    try:
        result = json.loads(raw)
    except json.JSONDecodeError as exc:
        return {
            "fixed_code": "",
            "changes": [],
            "security_notes": [],
            "warnings": ["Failed to parse LLM response as JSON."],
            "error": str(exc),
            "raw_response": raw,
        }

    return {
        "fixed_code": result.get("fixed_code", ""),
        "changes": result.get("changes", []),
        "security_notes": result.get("security_notes", []),
        "warnings": result.get("warnings", []),
    }

