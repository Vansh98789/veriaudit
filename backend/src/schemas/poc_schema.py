from pydantic import BaseModel


class PoCRequest(BaseModel):
    code: str
    report: dict | None = None
    rag_analysis: list[dict] | None = None
