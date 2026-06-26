"""EventBus over Redis Streams (演进方案 §2.1 / P1).

Broadcast semantics: every consumer process reads **every** event (XREAD from
``$``), so the API process's feed / WebSocket hub and any worker all see the
full stream. Publishers (API command side, Celery workers) only XADD — they
need no consumer loop.

Swapped in by ``EVENT_BUS_BACKEND=redis``; falls back to in-process if the
import/connection fails (see factory).

Reliability (P21): this is a **best-effort live fan-out** — each consumer starts
at ``$`` (only new events), so an API replica that's down misses events emitted
while offline. That's intentional for a live dashboard. **Durability where it
matters (batch work) is handled by Celery's Redis broker** (at-least-once with
acks), not this bus. For guaranteed delivery / replay, switch to Redis consumer
groups (XREADGROUP + XACK + pending-list reclaim) — noted as future work.

Multi-replica: WebSocket fan-out is already correct across replicas — every API
replica runs its own consumer + WebSocketHub, so each pushes the full stream to
its own connected clients. (Rate-limit counters use Redis storage when
RATE_LIMIT_REDIS=true, so they're shared too.)
"""
from __future__ import annotations

import asyncio
import json

from app.core.logger import logger

from .bus import Handler, _type_name
from .events import DomainEvent, event_from_envelope


class RedisStreamEventBus:
    def __init__(self, url: str, stream: str = "el:events", maxlen: int = 10000) -> None:
        self._url = url
        self._stream = stream
        self._maxlen = maxlen
        self._subs: dict[str, list[Handler]] = {}
        self._redis = None
        self._task: asyncio.Task | None = None
        self._stop = asyncio.Event()
        self._last_id = "$"

    def subscribe(self, event_type, handler: Handler) -> None:
        self._subs.setdefault(_type_name(event_type), []).append(handler)

    async def _client(self):
        if self._redis is None:
            import redis.asyncio as aioredis

            self._redis = aioredis.from_url(self._url, decode_responses=True)
        return self._redis

    async def publish(self, event: DomainEvent) -> None:
        r = await self._client()
        await r.xadd(
            self._stream,
            {
                "event_type": event.event_type,
                "data": json.dumps(event.model_dump(), ensure_ascii=False),
            },
            maxlen=self._maxlen,
            approximate=True,
        )

    async def start(self) -> None:
        """Verify connectivity and start the background consumer loop.

        Snapshots the stream's current end-id *before* spawning the loop, so any
        event published after start() returns is guaranteed to be consumed (no
        startup race) without replaying history.
        """
        r = await self._client()
        await r.ping()
        try:
            tail = await r.xrevrange(self._stream, count=1)
            self._last_id = tail[0][0] if tail else "0-0"
        except Exception:
            self._last_id = "0-0"
        self._stop.clear()
        self._task = asyncio.create_task(self._consume())
        logger.info(f"[events:redis] consuming stream '{self._stream}' from {self._last_id}")

    async def _consume(self) -> None:
        r = await self._client()
        while not self._stop.is_set():
            try:
                resp = await r.xread({self._stream: self._last_id}, block=1000, count=50)
            except Exception as e:
                logger.warning(f"[events:redis] xread error: {e}; retrying")
                await asyncio.sleep(1)
                continue
            if not resp:
                continue
            for _stream, messages in resp:
                for msg_id, fields in messages:
                    self._last_id = msg_id
                    await self._dispatch(fields)

    async def _dispatch(self, fields: dict) -> None:
        et = fields.get("event_type", "")
        handlers = self._subs.get(et)
        if not handlers:
            return
        try:
            payload = json.loads(fields.get("data") or "{}")
        except Exception:
            payload = {}
        event = event_from_envelope(et, payload)
        if event is None:
            return
        for h in handlers:
            try:
                await h(event)
            except Exception as e:
                name = getattr(h, "__qualname__", repr(h))
                logger.error(f"[events:redis] handler {name} failed on {et}: {e}")

    async def aclose(self) -> None:
        self._stop.set()
        if self._task:
            try:
                await asyncio.wait_for(self._task, timeout=2)
            except (asyncio.TimeoutError, asyncio.CancelledError):
                self._task.cancel()
        if self._redis is not None:
            await self._redis.aclose()
            self._redis = None
