"""Event bus package — domain events + pub/sub seam (演进方案 §2.1)."""
from __future__ import annotations

from .bus import EventBus, Handler, InProcessEventBus
from .events import (
    BatchCompleted,
    DomainEvent,
    FeedbackSubmitted,
    PrescriptionAudited,
    RiskFlagRaised,
)
from .durable import DurableConsumer
from .factory import make_event_bus
from .subscribers import RecentEventsFeed, feed, register_default_subscribers
from .ws_hub import WebSocketHub

__all__ = [
    "EventBus",
    "Handler",
    "InProcessEventBus",
    "DomainEvent",
    "PrescriptionAudited",
    "RiskFlagRaised",
    "FeedbackSubmitted",
    "BatchCompleted",
    "make_event_bus",
    "RecentEventsFeed",
    "feed",
    "register_default_subscribers",
    "WebSocketHub",
    "DurableConsumer",
]
