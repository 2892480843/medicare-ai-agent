"""CQRS 雏形 — command (同步写) / query (读) 分离 (演进方案 §2.2)."""
from __future__ import annotations

from .commands import CommandService
from .queries import QueryService

__all__ = ["CommandService", "QueryService"]
