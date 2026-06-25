"""Circuit breakers + timeout budget (演进方案 §3.4 / P2).

pybreaker's async path requires tornado (broken in this environment), so we use
a small async-native breaker implementing the same pattern:

    closed --(fail_max consecutive failures)--> open --(reset_timeout)--> half_open
    half_open --success--> closed   |   half_open --failure--> open

When OPEN, calls fast-fail with ``CircuitOpenError`` instead of waiting on a
hung dependency + retries, so the audit pipeline degrades to the rule engine
immediately (保命线).
"""
from __future__ import annotations

import time
from typing import Awaitable, Callable, TypeVar

from app.config import settings
from app.core.logger import logger

T = TypeVar("T")


class CircuitOpenError(Exception):
    """Raised when a breaker is OPEN — the caller should degrade immediately."""


class AsyncCircuitBreaker:
    def __init__(self, name: str, fail_max: int, reset_timeout: float) -> None:
        self.name = name
        self.fail_max = fail_max
        self.reset_timeout = reset_timeout
        self._fails = 0
        self._state = "closed"        # closed | open
        self._opened_at = 0.0

    @property
    def state(self) -> str:
        """Logical state: 'open' downgrades to 'half_open' once reset_timeout passes."""
        if self._state == "open" and (time.monotonic() - self._opened_at) >= self.reset_timeout:
            return "half_open"
        return self._state

    async def call(self, func: Callable[..., Awaitable[T]], *args, **kwargs) -> T:
        if self.state == "open":
            raise CircuitOpenError(f"{self.name} circuit open")
        try:
            result = await func(*args, **kwargs)
        except Exception:
            self._on_failure()
            raise
        self._on_success()
        return result

    def _on_failure(self) -> None:
        self._fails += 1
        if self._fails >= self.fail_max:
            was_open = self._state == "open"
            self._state = "open"
            self._opened_at = time.monotonic()  # also backs off failed half-open probes
            if not was_open:
                logger.warning(
                    f"[breaker:{self.name}] OPEN after {self._fails} consecutive failures"
                )

    def _on_success(self) -> None:
        if self._state != "closed":
            logger.info(f"[breaker:{self.name}] probe ok → CLOSED")
        self._fails = 0
        self._state = "closed"

    def reset(self) -> None:
        self._fails = 0
        self._state = "closed"
        self._opened_at = 0.0


# Process-wide breakers for the two external dependencies.
llm_breaker = AsyncCircuitBreaker(
    "llm", settings.breaker_fail_max, settings.breaker_reset_timeout
)
knows_breaker = AsyncCircuitBreaker(
    "knows", settings.breaker_fail_max, settings.breaker_reset_timeout
)
