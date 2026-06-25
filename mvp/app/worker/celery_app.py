"""Celery application (P1) — Redis broker/backend, JSON serialization.

Run a worker:
    cd mvp && STORE_BACKEND=postgres EVENT_BUS_BACKEND=redis \
        celery -A app.worker.celery_app:celery_app worker --loglevel=info

The worker shares state with the API via PostgreSQL + the Redis event stream, so
batch audits persist to the same DB and their events reach the API's WebSocket.
"""
from __future__ import annotations

import asyncio

from celery import Celery
from celery.signals import worker_process_init, worker_process_shutdown

from app.config import settings
from app.core.logger import logger

celery_app = Celery(
    "evidence_lens",
    broker=settings.redis_url,
    backend=settings.redis_url,
)
celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    task_track_started=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
)

# One event loop + initialized store per worker process (not per task).
_loop: asyncio.AbstractEventLoop | None = None


def get_loop() -> asyncio.AbstractEventLoop:
    global _loop
    if _loop is None:
        _loop = asyncio.new_event_loop()
        asyncio.set_event_loop(_loop)
    return _loop


@worker_process_init.connect
def _on_worker_init(**_kwargs) -> None:
    from app.services.storage.store import init_store

    loop = get_loop()
    loop.run_until_complete(init_store())
    logger.info("[celery] worker process initialized (store ready)")


@worker_process_shutdown.connect
def _on_worker_shutdown(**_kwargs) -> None:
    from app.services.storage.store import shutdown_store

    if _loop is not None:
        _loop.run_until_complete(shutdown_store())


# ensure tasks are registered when the app is imported
import app.worker.tasks  # noqa: E402,F401
