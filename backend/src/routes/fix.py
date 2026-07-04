from fastapi import APIRouter

from src.schemas.fix_schema import FixRequest
from src.services.fix_service import generate_fixed_code

router = APIRouter()


@router.post("/fix-code")
def fix_code_route(req: FixRequest):
    result = generate_fixed_code(req.code, req.report, req.rag_analysis)
    return {"success": True, **result}

