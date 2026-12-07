import json
import os

from fastapi import APIRouter
from groq import BadRequestError, Groq

from src.config.llm import GROQ_MODEL, json_task_params
from src.observability.tracing import record_llm_usage, span
from src.schemas.audit_schema import VesrionRequest
from src.services.audit_service import run_full_audit

# Retries with backoff on 429/5xx; a hard timeout so a stalled call cannot hang a request.
client = Groq(api_key=os.getenv("GROQ_API_KEY"), max_retries=4, timeout=90.0)

router = APIRouter()


def _summarize(result: dict) -> dict:
    report = result["report"]
    rag_by_id = {r["finding_id"]: r for r in result.get("rag_analysis", [])}

    findings_summary = []
    for f in report["findings"]:
        rag_item = rag_by_id.get(f["id"], {})
        findings_summary.append(
            {
                "id": f["id"],
                "title": f["title"],
                "category": f["category"],
                "severity": f["severity"],
                "refined_severity": rag_item.get("refined_severity"),
                "recommendation": f["recommendation"],
            }
        )

    return {
        "contract_name": report.get("contract_name"),
        "audit_summary": report.get("audit_summary"),
        "findings": findings_summary,
        "code_quality": report.get("code_quality"),
    }


@router.post("/version")
def compare_version(codes: VesrionRequest):
    report1 = run_full_audit(codes.code1)
    report2 = run_full_audit(codes.code2)

    summary1 = _summarize(report1)
    summary2 = _summarize(report2)

    # Inputs are the two guarded audit summaries, not raw source.
    messages = [
            {
                "role": "system",
                "content": (
                    "You are a professional smart contract auditor. "
                    "You will be given audit summaries for two versions of the "
                    "same contract. Decide which version is more secure overall "
                    "and explain why."
                ),
            },
            {
                "role": "user",
                "content": f"""
Version 1 audit summary:
{json.dumps(summary1, indent=2)}

Version 2 audit summary:
{json.dumps(summary2, indent=2)}

Return ONLY valid JSON in this exact structure:
{{
    "better_version": "version1 or version2",
    "reason": ["reason 1", "reason 2"]
}}
""",
            },
        ]
    content = ""
    with span("groq.version", kind="generation"):
        try:
            result = client.chat.completions.create(
                model=GROQ_MODEL,
                temperature=0.2,
                messages=messages,
                **json_task_params(),
            )
            record_llm_usage(result, model=GROQ_MODEL, input=messages)
            content = result.choices[0].message.content or ""
        except BadRequestError:
            content = ""

    try:
        comparison = json.loads(content)
    except json.JSONDecodeError:
        comparison = {"better_version": None, "reason": [], "error": "unparseable model output"}

    return {
        "success": True,
        "comparison": comparison,
        "report_v1": report1["report"],
        "report_v2": report2["report"],
    }
