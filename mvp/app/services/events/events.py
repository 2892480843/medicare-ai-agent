"""Domain events broadcast on the event bus.

These are the「领域事件」of 演进方案 §2.1: a command (audit / feedback) finishes
synchronously, then publishes one of these so downstream reactions (risk
recompute, dashboard materialization, alert push) run asynchronously without
blocking the主流程.
"""
from __future__ import annotations

from datetime import datetime, timezone

from pydantic import BaseModel, Field


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class DomainEvent(BaseModel):
    """Base class for all events. ``event_type`` is the subclass name and is
    used as the subscription key (both in-process and over Redis Streams)."""

    occurred_at: str = Field(default_factory=_now)
    actor: str | None = None  # who triggered it — identity audit trail (P6)

    @property
    def event_type(self) -> str:
        return type(self).__name__

    def to_envelope(self) -> dict:
        """Flat dict for wire transport (Redis Stream fields), tagged with type."""
        return {"event_type": self.event_type, **self.model_dump()}


class PrescriptionAudited(DomainEvent):
    """Emitted after a prescription audit command completes."""

    case_id: str
    engine: str                       # llm | llm+rule | rule_fallback | rule_engine
    violations_count: int
    high_severity_count: int = 0
    total_amount_cny: float = 0.0
    org_id: str | None = None
    batch_id: str | None = None


class RiskFlagRaised(DomainEvent):
    """Emitted when a derived risk signal crosses a threshold (F13)."""

    case_id: str | None = None
    dimension: str                    # org_risk | spend_surge | fund_solvent | ...
    target_id: str
    target_name: str = ""
    level: str                        # red | yellow | blue
    risk_score: float


class FeedbackSubmitted(DomainEvent):
    """Emitted when an auditor labels a violation (F7 对抗学习闭环)."""

    case_id: str
    violation_index: int
    verdict: str                      # correct | false_positive | needs_review


class BatchCompleted(DomainEvent):
    """Emitted when a batch audit job finishes."""

    batch_id: str
    total: int
    failed: int


# name → class, so wire transports (Redis Streams) can rebuild the typed event
EVENT_TYPES: dict[str, type[DomainEvent]] = {
    c.__name__: c
    for c in (PrescriptionAudited, RiskFlagRaised, FeedbackSubmitted, BatchCompleted)
}


def event_from_envelope(event_type: str, payload: dict) -> DomainEvent | None:
    """Rebuild a typed event from a wire envelope; None if the type is unknown."""
    cls = EVENT_TYPES.get(event_type)
    if cls is None:
        return None
    try:
        return cls(**payload)
    except Exception:
        return None
