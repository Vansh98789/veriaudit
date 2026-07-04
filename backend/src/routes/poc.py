from fastapi import APIRouter
from src.schemas.poc_schema import PoCRequest
from src.services.poc_services import generate_pocs

router = APIRouter()


@router.post("/poc")
def generate_poc_route(req: PoCRequest):
    result = generate_pocs(req.code, req.report, req.rag_analysis)
    return {"success": True, **result}
