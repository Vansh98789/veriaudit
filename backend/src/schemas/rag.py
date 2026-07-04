from pydantic import BaseModel


class RagRequest(BaseModel):
    report: str


class RagResponse(BaseModel):
    result: str
