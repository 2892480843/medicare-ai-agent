from typing import Literal

from pydantic import BaseModel, Field

from .evidence import Evidence
from .prescription import Prescription

ViolationType = Literal[
    "off_label_use",
    "overdose",
    "wrong_route",
    "wrong_frequency",
    "duration_too_long",
    "duration_too_short",
    "interaction",
    "duplicate",
    "contraindicated_population",
    "not_first_line",
    "lack_of_evidence",
]

Severity = Literal["low", "medium", "high"]
Verdict = Literal["violation", "suspicious", "compliant", "needs_review"]


class Hypothesis(BaseModel):
    id: str
    type: ViolationType
    drug: str
    description: str
    related_drugs: list[str] = Field(default_factory=list)


class Violation(BaseModel):
    type: ViolationType
    drug: str
    description: str
    severity: Severity
    verdict: Verdict
    reasoning_chain: list[str] = Field(default_factory=list)
    evidences: list[Evidence] = Field(default_factory=list)
    suggested_action: str
    estimated_amount_cny: float | None = None


class AuditReport(BaseModel):
    case_id: str
    prescription: Prescription
    violations: list[Violation] = Field(default_factory=list)
    total_estimated_amount_cny: float = 0.0
    audit_duration_ms: int = 0
    metadata: dict = Field(default_factory=dict)
