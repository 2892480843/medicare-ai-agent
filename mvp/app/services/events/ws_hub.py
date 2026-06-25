"""WebSocket fan-out hub — bridges the event bus to connected dashboards.

Registered as an event-bus subscriber at startup; every domain event it
receives is pushed to all live WebSocket clients. This replaces the前端轮询
of the态势看板 with real-time预警推送 (演进方案 §2.3 / §3.0).
"""
from __future__ import annotations

import asyncio

from app.core.logger import logger

from .bus import EventBus
from .events import (
    BatchCompleted,
    DomainEvent,
    FeedbackSubmitted,
    PrescriptionAudited,
    RiskFlagRaised,
)


class WebSocketHub:
    def __init__(self) -> None:
        self._conns: set = set()
        self._lock = asyncio.Lock()

    async def connect(self, ws) -> None:
        await ws.accept()
        async with self._lock:
            self._conns.add(ws)
        logger.info(f"[ws] client connected ({len(self._conns)} total)")

    async def disconnect(self, ws) -> None:
        async with self._lock:
            self._conns.discard(ws)

    @property
    def count(self) -> int:
        return len(self._conns)

    async def on_event(self, event: DomainEvent) -> None:
        """Event-bus subscriber: broadcast to every connected client."""
        if not self._conns:
            return
        msg = event.to_envelope()
        dead = []
        for ws in list(self._conns):
            try:
                await ws.send_json(msg)
            except Exception:
                dead.append(ws)
        if dead:
            async with self._lock:
                for ws in dead:
                    self._conns.discard(ws)

    def register(self, bus: EventBus) -> None:
        """Subscribe to all event types so the dashboard sees the full stream."""
        for et in (PrescriptionAudited, RiskFlagRaised, FeedbackSubmitted, BatchCompleted):
            bus.subscribe(et, self.on_event)
