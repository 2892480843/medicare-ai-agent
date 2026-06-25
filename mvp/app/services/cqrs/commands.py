"""Command side of CQRS (演进方案 §2.2).

Commands are the **synchronous** writes that need a real-time result (稽核 / 反馈).
They run through the decision layer, persist, and *then* publish a domain event
so downstream reactions (risk recompute, dashboard materialization, alert push)
happen asynchronously off the response path.

    用户提交处方 → [同步] 决策层出结果 → 同步返回 → [异步] 发布事件 → 下游订阅
"""
from __future__ import annotations

from app.core.logger import logger
from app.models.audit import AuditReport
from app.models.prescription import Prescription
from app.services.decision.router import DecisionRouter
from app.services.events.bus import EventBus
from app.services.events.events import FeedbackSubmitted, PrescriptionAudited
from app.services.storage.store import get_store


def _org_of(rx: Prescription) -> str | None:
    # Prescriptions carry no org; settlement-derived audits may (future).
    return getattr(rx, "org_id", None)


class CommandService:
    """Synchronous command handlers. Constructed per request from app state."""

    def __init__(
        self, knows=None, bus: EventBus | None = None, actor: str | None = None
    ) -> None:
        self.knows = knows
        self.bus = bus
        self.actor = actor  # acting user — stamped on emitted events (P6)

    async def audit(
        self, rx: Prescription, batch_id: str | None = None
    ) -> AuditReport:
        """稽核命令：分级路由出结果 → 落库 → 发布 PrescriptionAudited。"""
        report = await DecisionRouter(self.knows).audit(rx)
        await get_store().save_audit(report, batch_id=batch_id)
        await self._publish_audited(rx, report, batch_id)
        return report

    async def _publish_audited(
        self, rx: Prescription, report: AuditReport, batch_id: str | None
    ) -> None:
        if not self.bus:
            return
        high = sum(1 for v in report.violations if getattr(v, "severity", "") == "high")
        await self.bus.publish(
            PrescriptionAudited(
                actor=self.actor,
                case_id=report.case_id,
                engine=str(report.metadata.get("engine", "llm")),
                violations_count=len(report.violations),
                high_severity_count=high,
                total_amount_cny=report.total_estimated_amount_cny or 0.0,
                org_id=_org_of(rx),
                batch_id=batch_id,
            )
        )

    async def submit_feedback(
        self,
        case_id: str,
        violation_index: int,
        verdict: str,
        comment: str | None = None,
    ) -> dict:
        """反馈命令：落库 → 发布 FeedbackSubmitted（驱动 F7 对抗学习闭环）。"""
        item = await get_store().add_feedback(
            case_id, violation_index, verdict, comment
        )
        if self.bus:
            await self.bus.publish(
                FeedbackSubmitted(
                    actor=self.actor,
                    case_id=case_id,
                    violation_index=violation_index,
                    verdict=verdict,
                )
            )
        return item
