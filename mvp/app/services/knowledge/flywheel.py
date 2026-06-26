"""监管飞轮 (演进方案 §3.2 / §2.1 — F7 对抗学习闭环).

Two event subscribers turn every audit + feedback into accumulating knowledge:
  - on PrescriptionAudited → embed the case and upsert into the vector index
    (corpus grows automatically as the system is used)
  - on FeedbackSubmitted   → label that case vector with the auditor's verdict
    (corrections flow back)

`retrieve_similar` then returns Top-K labeled历史判例 for a new case — the
「相似案例自动召回」. With RAG_ENABLED + an LLM, these become few-shot context;
even without the LLM they power a "similar cases" panel and precision review.
"""
from __future__ import annotations

import asyncio

from app.config import settings
from app.core.logger import logger
from app.services.events.bus import EventBus
from app.services.events.events import (
    DomainEvent,
    FeedbackSubmitted,
    PrescriptionAudited,
)
from app.services.knowledge.embedder import get_embedder
from app.services.knowledge.vector_store import PgVectorStore
from app.services.storage.store import get_store


def case_text_from_audit(audit: dict) -> str:
    rx = audit.get("prescription", {}) or {}
    dx = "; ".join(d.get("text", "") for d in rx.get("diagnosis", []))
    meds = "; ".join(m.get("name_cn", "") for m in rx.get("medications", []))
    viol = "; ".join(
        f"{v.get('type')}:{v.get('drug')}" for v in audit.get("violations", [])
    )
    return f"诊断: {dx} | 用药: {meds} | 违规: {viol}"


def case_text_from_rx(rx: dict) -> str:
    dx = "; ".join(d.get("text", "") for d in rx.get("diagnosis", []))
    meds = "; ".join(m.get("name_cn", "") for m in rx.get("medications", []))
    return f"诊断: {dx} | 用药: {meds}"


class Flywheel:
    def __init__(self) -> None:
        self.store = PgVectorStore()
        self.embedder = get_embedder()

    async def on_audited(self, event: DomainEvent) -> None:
        if not isinstance(event, PrescriptionAudited):
            return
        audit = await get_store().get_audit(event.case_id)
        if not audit:
            return
        text = case_text_from_audit(audit)
        emb = await asyncio.to_thread(self.embedder.embed, text)
        await self.store.upsert(
            event.case_id, emb, text,
            meta={"engine": event.engine, "violations": event.violations_count},
        )

    async def on_feedback(self, event: DomainEvent) -> None:
        if not isinstance(event, FeedbackSubmitted):
            return
        await self.store.label(event.case_id, event.verdict)

    async def retrieve_similar(
        self, text: str, k: int | None = None, exclude: str | None = None
    ) -> list[dict]:
        emb = await asyncio.to_thread(self.embedder.embed, text)
        return await self.store.search(
            emb, k=k or settings.rag_top_k, exclude_case_id=exclude
        )

    def register(self, bus: EventBus) -> None:
        bus.subscribe(PrescriptionAudited, self.on_audited)
        bus.subscribe(FeedbackSubmitted, self.on_feedback)
        logger.info("[flywheel] subscribed (index on audit, label on feedback)")


def build_fewshot_block(similar: list[dict]) -> str:
    """Format retrieved cases as a few-shot block for LLM prompt injection."""
    if not similar:
        return ""
    lines = ["以下是历史相似判例（供参考，注意其稽核结论与人工标注）:"]
    for i, s in enumerate(similar, 1):
        label = f"，人工标注={s['verdict']}" if s.get("verdict") else ""
        lines.append(f"{i}. [{s['similarity']:.2f}] {s['text']}{label}")
    return "\n".join(lines)
