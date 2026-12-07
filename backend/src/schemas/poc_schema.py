from pydantic import BaseModel, Field

from src.schemas.audit_schema import MAX_SOURCE_CHARS


class PoCRequest(BaseModel):
    code: str = Field(min_length=1, max_length=MAX_SOURCE_CHARS)
    report: dict | None = None
    rag_analysis: list[dict] | None = None
