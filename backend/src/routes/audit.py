from fastapi import APIRouter

from src.schemas.audit_schema import ContractRequest

from src.services.ast_service import parse_contract
from src.services.feature_extractor import extract_features
from src.services.slither_service import run_slither
from src.services.mythril_service import run_mythril
from src.services.llm_service import analyze_with_llm

router = APIRouter()


@router.post("/llm-analysis")
def llm_analysis(req: ContractRequest):

    ast_data = parse_contract(req.code)
    features = extract_features(ast_data)
    slither_findings = run_slither(req.code)
    mythril_findings = run_mythril(req.code)

    analysis_bundle = {
        "ast": ast_data,
        "features": features,
        "slither": slither_findings,
        "mythril": mythril_findings,
    }

    report = analyze_with_llm(req.code, analysis_bundle)

    return {"success": True, "report": report}
