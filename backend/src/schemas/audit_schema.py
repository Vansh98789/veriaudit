from pydantic import BaseModel


class ContractRequest(BaseModel):
    code: str


class VesrionRequest(BaseModel):
    code1: str
    code2: str
