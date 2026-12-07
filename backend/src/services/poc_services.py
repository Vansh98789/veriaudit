from src.services.audit_service import run_full_audit
from src.services.poc_llm import generate_poc

POC_SEVERITIES = {"High", "Medium"}


def generate_pocs(
    code: str, report: dict | None = None, rag_analysis: list[dict] | None = None
) -> dict:
    if report is None or rag_analysis is None:
        audit_result = run_full_audit(code)
        report = audit_result["report"]
        rag_analysis = audit_result["rag_analysis"]

    rag_by_id = {r["finding_id"]: r for r in rag_analysis}

    pocs = []
    for finding in report["findings"]:
        if finding["severity"] not in POC_SEVERITIES:
            continue
        if finding.get("source") == "guardrail":
            continue  # injection alert, not an exploitable contract bug

        rag_item = rag_by_id.get(finding["id"])

        try:
            test_code = generate_poc(code, finding, rag_item)
            status = "generated"
        except Exception:
            test_code = None
            status = "error"

        pocs.append(
            {
                "finding_id": finding["id"],
                "title": finding["title"],
                "severity": finding["severity"],
                "status": status,
                "test_code": test_code,
            }
        )

    return {"pocs": pocs}


def generate_pocs_for_code(code: str) -> dict:
    return generate_pocs(code)
