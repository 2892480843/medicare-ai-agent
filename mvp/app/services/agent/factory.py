"""Factory selecting the auditor implementation.

AGENT_MODE (from settings, default "llm"):
  - "llm"  : LLM-based AuditOrchestrator (needs LLM_API_KEY; KnowS live/mock)
  - "mock" / "rule" : deterministic RuleBasedAuditor (no LLM, no KnowS key)
"""
from __future__ import annotations

from app.config import settings
from app.core.logger import logger


def make_auditor(knows=None):
    """Return an object with `.audit(rx) -> AuditReport`.

    `knows` is only required for the LLM orchestrator; the rule engine does
    not call KnowS directly (it reuses mock fixtures for evidence).
    """
    mode = (settings.agent_mode or "llm").lower()
    if mode in {"mock", "rule", "rule_engine"}:
        from .rule_engine import RuleBasedAuditor
        logger.info("[auditor] engine=rule_engine (no LLM, no KnowS)")
        return RuleBasedAuditor()

    from .orchestrator import AuditOrchestrator
    if knows is None:
        from app.services.knows.factory import make_knows_client
        knows = make_knows_client()
    logger.info("[auditor] engine=llm_orchestrator (KnowS=%s)", settings.knows_mode)
    return AuditOrchestrator(knows)
