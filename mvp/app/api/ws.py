"""WebSocket endpoint for real-time监管预警 push (P1).

The frontend态势看板 opens /api/v1/ws/alerts and receives every domain event
live (audit completed / risk flag raised / batch done), replacing REST polling.
"""
from __future__ import annotations

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.core.logger import logger

router = APIRouter(tags=["ws"])


@router.websocket("/ws/alerts")
async def ws_alerts(ws: WebSocket) -> None:
    hub = ws.app.state.ws_hub
    await hub.connect(ws)
    try:
        # send recent backlog so a fresh client isn't blank until the next event
        from app.services.events.subscribers import feed

        for envelope in reversed(feed.recent(20)):
            await ws.send_json(envelope)
        # keep the socket open; we don't expect inbound messages
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        await hub.disconnect(ws)
    except Exception as e:  # noqa: BLE001 — never let one socket crash the route
        logger.warning(f"[ws] closing on error: {e}")
        await hub.disconnect(ws)
