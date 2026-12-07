from src.observability.tracing import current_trace_id, span
from src.services.ast_service import parse_contract
from src.services.feature_extractor import extract_features
from src.services.slither_service import run_slither
from src.services.mythril_service import run_mythril
from src.services.llm_service import analyze_with_llm

from rag.pipeline.rag_pipeline import rag_pipeline


def run_full_audit(code: str):

    with span("ast.parse"):
        ast_data = parse_contract(code)

    with span("features.extract"):
        features = extract_features(ast_data)

    with span("slither"):
        slither_findings = run_slither(code)

    with span("mythril"):
        mythril_findings = run_mythril(code)

    analysis_bundle = {
        "ast": ast_data,
        "features": features,
        "slither": slither_findings,
        "mythril": mythril_findings,
    }

    with span("llm.audit"):
        audit_report = analyze_with_llm(code, analysis_bundle)

    with span("rag", findings=len(audit_report.get("findings", []))):
        rag_result = rag_pipeline(audit_report)

    return {
        "success": True,
        "trace_id": current_trace_id(),
        "report": audit_report,
        "rag_analysis": rag_result,
    }
