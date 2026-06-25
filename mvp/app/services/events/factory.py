"""Select the event-bus backend from config.

EVENT_BUS_BACKEND:
  - "memory" (default) : in-process, zero infra
  - "redis"            : Redis Streams (P1), cross-process / Celery worker fan-out

Falls back to in-process if the redis backend is requested but unavailable, so
a misconfigured env never stops the app from booting.
"""
from __future__ import annotations

from app.config import settings
from app.core.logger import logger

from .bus import EventBus, InProcessEventBus


def make_event_bus() -> EventBus:
    backend = (settings.event_bus_backend or "memory").lower()
    if backend == "redis":
        try:
            from .redis_bus import RedisStreamEventBus

            logger.info("[events] backend=redis (Redis Streams)")
            return RedisStreamEventBus(settings.redis_url)
        except Exception as e:
            logger.warning(
                f"[events] redis backend unavailable ({e}); using in-process"
            )
    logger.info("[events] backend=memory (in-process)")
    return InProcessEventBus()
