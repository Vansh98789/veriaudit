from fastapi import APIRouter
from pydantic import BaseModel

from src.services.audit_service import run_full_audit

router = APIRouter()


class AuditRequest(BaseModel):
    code: str


@router.post("/audit")
def audit_contract(req: AuditRequest):
    return run_full_audit(req.code)
