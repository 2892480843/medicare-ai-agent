"""Event bus interface + in-process implementation.

`EventBus` is the seam (演进方案 §2.1「Event Bus」). The default
`InProcessEventBus` needs zero infrastructure; `RedisStreamEventBus` (P1) swaps
in via config for cross-process / worker fan-out without touching publishers.
"""
from __future__ import annotations

import asyncio
from typing import Awaitable, Callable, Protocol, runtime_checkable

from app.core.logger import logger

from .events import DomainEvent

Handler = Callable[[DomainEvent], Awaitable[None]]


def _type_name(event_type: type[DomainEvent] | str) -> str:
    return event_type if isinstance(event_type, str) else event_type.__name__


@runtime_checkable
class EventBus(Protocol):
    """Publish/subscribe contract. Publishers depend only on this."""

    def subscribe(self, event_type: type[DomainEvent] | str, handler: Handler) -> None: ...
    async def publish(self, event: DomainEvent) -> None: ...
    async def start(self) -> None: ...
    async def aclose(self) -> None: ...


class InProcessEventBus:
    """In-process pub/sub.

    ``publish()`` is fire-and-forget: each handler runs as a background task so
    the command path (audit / feedback) returns immediately — this is what makes
    「事件异步广播，不阻塞主流程」true. A failing handler is logged and isolated,
    never propagated back to the publisher.
    """

    def __init__(self) -> None:
        self._subs: dict[str, list[Handler]] = {}
        self._tasks: set[asyncio.Task] = set()

    def subscribe(self, event_type: type[DomainEvent] | str, handler: Handler) -> None:
        self._subs.setdefault(_type_name(event_type), []).append(handler)

    async def publish(self, event: DomainEvent) -> None:
        handlers = self._subs.get(event.event_type, [])
        if not handlers:
            return
        for h in handlers:
            task = asyncio.create_task(self._run(h, event))
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

    async def _run(self, handler: Handler, event: DomainEvent) -> None:
        try:
            await handler(event)
        except Exception as e:  # one bad subscriber must not break the others
            name = getattr(handler, "__qualname__", repr(handler))
            logger.error(f"[events] handler {name} failed on {event.event_type}: {e}")

    async def start(self) -> None:
        return None

    async def aclose(self) -> None:
        """Let in-flight handlers finish (best-effort) on shutdown."""
        if self._tasks:
            await asyncio.gather(*list(self._tasks), return_exceptions=True)
