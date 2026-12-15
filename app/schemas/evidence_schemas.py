from pydantic import BaseModel


class EvidenceResponse(BaseModel):
    code: str
    title: str
    description: str
    severity: str
    detector: str
    confidence: float | None
    evidence_details: dict | None = None
