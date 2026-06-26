"""Durable event delivery via Redis Streams consumer groups (P22).

The broadcast bus ([redis_bus.py]) is best-effort live fan-out — each consumer
reads from ``$`` (only new events), so a consumer that's down misses events.
That's right for the live dashboard. **For work that must run exactly/at-least
once even across downtime** (report generation, external notifications,
settlement → risk recompute), use this `DurableConsumer`:

  - a **consumer group** tracks the last-delivered id, so events published while
    no consumer is running are still delivered when one returns (XREADGROUP ">")
  - **crash recovery**: on start, this consumer's un-acked messages (its PEL) are
    re-read (XREADGROUP "0") and reprocessed
  - **reclaim**: messages stuck on a dead consumer are taken over (XAUTOCLAIM)
  - **dead-letter**: a message that fails `max_deliveries` times is moved to a
    DLQ stream and acked, so one poison event can't block the group forever
"""
from __future__ import annotations

import asyncio
import json

from app.core.logger import logger

from .bus import Handler, _type_name
from .events import DomainEvent, event_from_envelope


class DurableConsumer:
    def __init__(
        self,
        url: str,
        group: str,
        consumer: str,
        stream: str = "el:events",
        dlq_stream: str = "el:events:dlq",
        max_deliveries: int = 5,
        reclaim_min_idle_ms: int = 60_000,
    ) -> None:
        self._url = url
        self._group = group
        self._consumer = consumer
        self._stream = stream
        self._dlq = dlq_stream
        self._max = max_deliveries
        self._reclaim_idle = reclaim_min_idle_ms
        self._subs: dict[str, list[Handler]] = {}
        self._redis = None
        self._task: asyncio.Task | None = None
        self._stop = asyncio.Event()

    def subscribe(self, event_type, handler: Handler) -> None:
        self._subs.setdefault(_type_name(event_type), []).append(handler)

    async def _client(self):
        if self._redis is None:
            import redis.asyncio as aioredis

            self._redis = aioredis.from_url(self._url, decode_responses=True)
        return self._redis

    async def ensure_group(self) -> None:
        r = await self._client()
        try:
            # id="$": group starts from now; events after this are durably tracked
            await r.xgroup_create(self._stream, self._group, id="$", mkstream=True)
            logger.info(f"[durable] group '{self._group}' created on '{self._stream}'")
        except Exception as e:  # BUSYGROUP = already exists → fine
            if "BUSYGROUP" not in str(e):
                raise

    async def start(self) -> None:
        await self.ensure_group()
        self._stop.clear()
        self._task = asyncio.create_task(self._consume())
        logger.info(f"[durable] consuming as '{self._consumer}' in '{self._group}'")

    async def _consume(self) -> None:
        r = await self._client()
        backlog = True  # first pass drains this consumer's un-acked PEL (crash recovery)
        while not self._stop.is_set():
            try:
                resp = await r.xreadgroup(
                    self._group, self._consumer,
                    {self._stream: "0" if backlog else ">"},
                    count=20, block=1000,
                )
            except Exception as e:
                logger.warning(f"[durable] xreadgroup error: {e}; retry")
                await asyncio.sleep(1)
                continue
            delivered = sum(len(msgs) for _s, msgs in resp) if resp else 0
            if backlog and delivered == 0:
                backlog = False  # PEL drained → switch to new messages
                await self._reclaim(r)
                continue
            for _stream, messages in resp or []:
                for msg_id, fields in messages:
                    await self._handle(r, msg_id, fields)
            if backlog and delivered < 20:
                backlog = False

    async def _handle(self, r, msg_id: str, fields: dict) -> None:
        et = fields.get("event_type", "")
        try:
            payload = json.loads(fields.get("data") or "{}")
        except Exception:
            payload = {}
        event = event_from_envelope(et, payload) or DomainEvent()
        handlers = self._subs.get(et, [])
        ok = True
        for h in handlers:
            try:
                await h(event)
            except Exception as e:
                ok = False
                logger.error(f"[durable] handler failed on {et} ({msg_id}): {e}")
        if ok:
            await r.xack(self._stream, self._group, msg_id)
            return
        # failed → dead-letter if it has already been delivered too many times
        deliveries = await self._delivery_count(r, msg_id)
        if deliveries >= self._max:
            await r.xadd(self._dlq, {"event_type": et, "data": fields.get("data", ""),
                                     "failed_id": msg_id, "deliveries": deliveries})
            await r.xack(self._stream, self._group, msg_id)
            logger.error(f"[durable] dead-lettered {msg_id} after {deliveries} tries")
        # else: leave un-acked → redelivered next loop / reclaimed

    async def _delivery_count(self, r, msg_id: str) -> int:
        try:
            pend = await r.xpending_range(self._stream, self._group, msg_id, msg_id, 1)
            return pend[0]["times_delivered"] if pend else 1
        except Exception:
            return 1

    async def _reclaim(self, r) -> None:
        """Take over messages stuck on dead consumers (idle > threshold)."""
        try:
            await r.xautoclaim(
                self._stream, self._group, self._consumer,
                min_idle_time=self._reclaim_idle, start_id="0-0", count=20,
            )
        except Exception:
            pass  # older redis without XAUTOCLAIM → skip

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
