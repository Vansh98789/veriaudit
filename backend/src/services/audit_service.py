from src.services.ast_service import parse_contract
from src.services.feature_extractor import extract_features
from src.services.slither_service import run_slither
from src.services.mythril_service import run_mythril
from src.services.llm_service import analyze_with_llm

from rag.pipeline.rag_pipeline import rag_pipeline


def run_full_audit(code: str):

    ast_data = parse_contract(code)

    features = extract_features(ast_data)

    slither_findings = run_slither(code)

    mythril_findings = run_mythril(code)

    analysis_bundle = {
        "ast": ast_data,
        "features": features,
        "slither": slither_findings,
        "mythril": mythril_findings,
    }

    audit_report = analyze_with_llm(code, analysis_bundle)

    rag_result = rag_pipeline(audit_report)

    return {
        "success": True,
        "report": audit_report,
        "rag_analysis": rag_result,
    }
