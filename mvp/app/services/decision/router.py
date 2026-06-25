"""分级路由 — the稽核决策层 of 演进方案 §3.0.

Tiering: 规则引擎先行（毫秒、确定性、近零成本）→ 未命中/可疑才上 Agent（秒级、智能）
→ Agent 故障熔断降级回规则引擎（保命线）.

This formalizes what the MVP already does inside `AuditOrchestrator`
(`audit_with_fallback` + rule-engine merge) into one explicit, configurable
layer that the command side depends on instead of reaching for `make_auditor`.
"""
from __future__ import annotations

import asyncio
import time

from app.config import settings
from app.core.logger import logger
from app.models.audit import AuditReport
from app.models.prescription import Prescription


class DecisionRouter:
    """Route an audit through the rule/Agent tiers.

    mode:
      - "ensemble" (default): go straight to the Agent orchestrator, which
        already unions LLM ∪ rule-engine findings — the proven recall baseline
        (二元 97.8% / 类型 93.3% on the golden set). Agent internally degrades to
        the rule engine on LLM fault.
      - "rule_first": run the rule engine first; if it finds violations,
        short-circuit and return immediately (LLM skipped — 命中即返回，最省
        成本/延迟). Only rule-misses escalate to the Agent. Trades a little
        recall (LLM-only findings on rule-hit cases) for speed/cost.
    """

    def __init__(self, knows=None, mode: str | None = None) -> None:
        self.knows = knows
        self.mode = (mode or settings.decision_mode or "ensemble").lower()

    async def audit(self, rx: Prescription) -> AuditReport:
        if self.mode == "rule_first":
            return await self._rule_first(rx)
        return await self._agent(rx)

    async def _agent(self, rx: Prescription) -> AuditReport:
        # make_auditor honours AGENT_MODE (llm orchestrator vs pure rule engine);
        # the orchestrator itself handles LLM-fault → rule degradation + merge.
        from app.services.agent.factory import make_auditor

        auditor = make_auditor(self.knows)
        budget = settings.audit_timeout_seconds
        try:
            # 超时预算 (PRD P95 ≤15s): if the Agent path blows the budget, stop
            # waiting and degrade to the deterministic rule engine.
            return await asyncio.wait_for(auditor.audit(rx), timeout=budget)
        except asyncio.TimeoutError:
            logger.warning(
                f"[router] {rx.case_id} exceeded {budget}s budget → degrade to rules"
            )
            from app.services.agent.rule_engine import RuleBasedAuditor

            report = await RuleBasedAuditor().audit(rx)
            report.metadata = {**report.metadata, "engine": "rule_timeout"}
            return report

    async def _rule_first(self, rx: Prescription) -> AuditReport:
        from app.services.agent.rule_engine import RuleBasedAuditor

        t0 = time.monotonic()
        rule_report = await RuleBasedAuditor().audit(rx)
        if rule_report.violations:
            took = int((time.monotonic() - t0) * 1000)
            logger.info(
                f"[router] {rx.case_id} rule-first short-circuit: "
                f"{len(rule_report.violations)} hit in {took}ms, LLM skipped"
            )
            rule_report.metadata = {
                **rule_report.metadata,
                "engine": "rule_first",
                "router": "short_circuit",
            }
            return rule_report

        logger.info(f"[router] {rx.case_id} rule miss → escalate to Agent")
        report = await self._agent(rx)
        report.metadata = {**report.metadata, "router": "escalated"}
        return report
