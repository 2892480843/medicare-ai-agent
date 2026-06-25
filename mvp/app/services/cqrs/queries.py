"""Query side of CQRS (演进方案 §2.2).

Reads go through here, separate from the command side. Today they read the same
store; the seam is what lets reads later move to **materialized views** updated
by event subscribers (看板/线索/画像查询走预物化视图) without changing callers.
"""
from __future__ import annotations

from app.services.events.subscribers import RecentEventsFeed, feed as default_feed
from app.services.storage.store import get_store


class QueryService:
    """Read-side handlers. Cheap to construct; holds no per-request state."""

    def __init__(self, feed: RecentEventsFeed | None = None) -> None:
        self.feed = feed or default_feed

    # ---- dashboard / situational ----
    async def dashboard_stats(self) -> dict:
        return await get_store().stats()

    async def regulation_stats(self) -> dict:
        return await get_store().regulation_stats()

    def recent_events(self, limit: int = 50) -> list[dict]:
        """Newest domain events — powers the态势看板 live feed (WS bridge in P1)."""
        return self.feed.recent(limit=limit)

    # ---- listings ----
    async def list_audits(
        self,
        limit: int = 20,
        offset: int = 0,
        batch_id: str | None = None,
        violation_type: str | None = None,
        severity: str | None = None,
    ) -> dict:
        store = get_store()
        items = await store.list_audits(
            limit=limit,
            offset=offset,
            batch_id=batch_id,
            violation_type=violation_type,
            severity=severity,
        )
        return {
            "items": items,
            "total": await store.count_audits(),
            "limit": limit,
            "offset": offset,
        }

    async def get_audit(self, case_id: str) -> dict | None:
        return await get_store().get_audit(case_id)

    async def list_leads(
        self,
        module: str | None = None,
        lead_type: str | None = None,
        min_score: float = 0.0,
        limit: int = 100,
    ) -> list[dict]:
        return await get_store().list_leads(
            module=module, lead_type=lead_type, min_score=min_score, limit=limit
        )
