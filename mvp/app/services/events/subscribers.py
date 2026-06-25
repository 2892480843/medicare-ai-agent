"""Default event subscribers — the「下游异步反应」of 演进方案 §2.1.

Wired once at startup. Each is fire-and-forget (runs off the command path):
  1. audit_trail   — every event to the compliance log (医保合规: 谁/何时/做了什么)
  2. recent feed   — ring buffer powering the态势看板 (REST now, WebSocket in P1)
  3. risk_escalation — a high-severity audit derives an org-level RiskFlagRaised,
                       demonstrating event chaining (稽核完成 → 风险研判) without
                       blocking the synchronous audit response.
"""
from __future__ import annotations

from collections import deque

from app.core.logger import logger

from .bus import EventBus
from .events import (
    BatchCompleted,
    DomainEvent,
    FeedbackSubmitted,
    PrescriptionAudited,
    RiskFlagRaised,
)


class RecentEventsFeed:
    """Newest-first ring buffer of recent events for the situational dashboard."""

    def __init__(self, maxlen: int = 200) -> None:
        self._events: deque[dict] = deque(maxlen=maxlen)

    async def record(self, event: DomainEvent) -> None:
        self._events.appendleft(event.to_envelope())

    def recent(self, limit: int = 50) -> list[dict]:
        return list(self._events)[:limit]


# Process-wide feed, read by the dashboard endpoint and the WS bridge (P1).
feed = RecentEventsFeed()


async def _audit_trail(event: DomainEvent) -> None:
    # identity audit trail (P6): who did what, when — 医保合规要求
    actor = getattr(event, "actor", None) or "system"
    logger.info(
        f"[audit] actor={actor} action={event.event_type} "
        f"at={event.occurred_at} :: {event.model_dump()}"
    )


def _make_risk_escalation(bus: EventBus):
    async def _handler(event: DomainEvent) -> None:
        if not isinstance(event, PrescriptionAudited):
            return
        if event.high_severity_count >= 1 and event.org_id:
            await bus.publish(
                RiskFlagRaised(
                    case_id=event.case_id,
                    dimension="org_risk",
                    target_id=event.org_id,
                    level="red" if event.high_severity_count >= 2 else "yellow",
                    risk_score=min(100.0, 50.0 + 20.0 * event.high_severity_count),
                )
            )

    return _handler


async def _metrics_sub(event: DomainEvent) -> None:
    # P8: feed Prometheus counters (no-op if prometheus_client absent)
    from app.core.metrics import record_audit, record_event

    record_event(event.event_type)
    if isinstance(event, PrescriptionAudited):
        record_audit(event.engine, event.violations_count)


def register_default_subscribers(bus: EventBus) -> RecentEventsFeed:
    all_events = (PrescriptionAudited, RiskFlagRaised, FeedbackSubmitted, BatchCompleted)
    for et in all_events:
        bus.subscribe(et, _audit_trail)
        bus.subscribe(et, feed.record)
        bus.subscribe(et, _metrics_sub)
    bus.subscribe(PrescriptionAudited, _make_risk_escalation(bus))
    logger.info(
        "[events] default subscribers registered "
        "(audit_trail, feed, metrics, risk_escalation)"
    )
    return feed
