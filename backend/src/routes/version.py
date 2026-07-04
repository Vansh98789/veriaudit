import json
import os

from fastapi import APIRouter
from groq import Groq

from src.services.audit_service import run_full_audit
from src.schemas.audit_schema import VesrionRequest

client = Groq(api_key=os.getenv("GROQ_API_KEY"))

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

    result = client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        response_format={"type": "json_object"},
        temperature=0.2,
        messages=[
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
        ],
    )

    content = result.choices[0].message.content

    try:
        comparison = json.loads(content)
    except json.JSONDecodeError:
        comparison = {"better_version": None, "reason": [], "_raw": content}

    return {
        "success": True,
        "comparison": comparison,
        "report_v1": report1["report"],
        "report_v2": report2["report"],
    }
