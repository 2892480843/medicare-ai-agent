"""Celery tasks (P1) — one audit per task, off the API process.

Shares state with the API through PostgreSQL (store) + Redis (event stream), so
results persist to the same DB and emitted events reach the live dashboard.
"""
from __future__ import annotations

from app.core.logger import logger
from app.worker.celery_app import celery_app, get_loop

# Per-worker-process singletons (created once, reused across tasks).
_bus = None
_knows = None


def _bus_singleton():
    global _bus
    if _bus is None:
        from app.services.events.factory import make_event_bus

        _bus = make_event_bus()
    return _bus


def _knows_singleton():
    global _knows
    if _knows is None:
        from app.services.knows.factory import make_knows_client

        _knows = make_knows_client()
    return _knows


@celery_app.task(name="audit_case", bind=True, max_retries=2, default_retry_delay=5)
def audit_case_task(self, rx_dict: dict, batch_id: str | None = None) -> dict:
    from app.models.prescription import Prescription
    from app.services.cqrs.commands import CommandService
    from app.services.events.events import BatchCompleted
    from app.services.storage.store import get_store

    async def _run() -> dict:
        rx = Prescription(**rx_dict)
        bus = _bus_singleton()
        store = get_store()
        cmd = CommandService(knows=_knows_singleton(), bus=bus)
        failed = False
        try:
            await cmd.audit(rx, batch_id=batch_id)
        except Exception as e:  # noqa: BLE001 — record failure, keep batch moving
            failed = True
            logger.error(f"[celery] audit {rx.case_id} failed: {e}")
        if batch_id:
            await store.increment_batch(batch_id, failed=failed)
            b = await store.get_batch(batch_id)
            if b and b.get("status") == "done":
                await bus.publish(BatchCompleted(
                    batch_id=batch_id,
                    total=b.get("total", 0),
                    failed=b.get("failed", 0),
                ))
        return {"case_id": rx.case_id, "failed": failed}

    return get_loop().run_until_complete(_run())
