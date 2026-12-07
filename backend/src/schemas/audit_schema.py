from pydantic import BaseModel, Field

# Matches src.services.guardrails.MAX_SOURCE_CHARS; enforced at the API boundary
# so oversized payloads are rejected before any tool or LLM runs.
MAX_SOURCE_CHARS = 60_000


class ContractRequest(BaseModel):
    code: str = Field(min_length=1, max_length=MAX_SOURCE_CHARS)


class VesrionRequest(BaseModel):
    code1: str = Field(min_length=1, max_length=MAX_SOURCE_CHARS)
    code2: str = Field(min_length=1, max_length=MAX_SOURCE_CHARS)
