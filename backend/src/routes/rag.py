from fastapi import APIRouter
from pydantic import BaseModel, Field

from src.schemas.audit_schema import MAX_SOURCE_CHARS

from src.services.audit_service import run_full_audit

router = APIRouter()


class AuditRequest(BaseModel):
    code: str = Field(min_length=1, max_length=MAX_SOURCE_CHARS)


@router.post("/audit")
def audit_contract(req: AuditRequest):
    return run_full_audit(req.code)
