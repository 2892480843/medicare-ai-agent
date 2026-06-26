"""Audit storage layer.

``StoreProtocol`` is the seam: every persistence call in the app goes through
this interface, so the concrete backend is swappable without touching API
routes or detectors. ``AuditStore`` below is the JSON-file implementation
(MVP default); a future ``PostgresStore`` only has to satisfy the same
interface and ``get_store()`` picks the backend by config — see
生产架构演进方案.md §3.1.

Trade-off: SQLite/Postgres would be production-grade. For an MVP demo with
<10k audits, a single JSON file + asyncio.Lock is simpler and zero-config.
Swap to SQLAlchemy when concurrent writes become real.
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol
from uuid import uuid4

from app.core.logger import logger
from app.models.audit import AuditReport


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class StoreProtocol(Protocol):
    """Persistence interface the rest of the app depends on.

    Any backend (JSON file, Postgres, ...) that implements these 23 methods
    is a drop-in for ``get_store()``. Business code (API routes, detectors,
    copilot) imports only this contract, never a concrete store.
    """

    # ---------- audits ----------
    async def save_audit(self, report: AuditReport, batch_id: str | None = None) -> None: ...
    async def list_audits(
        self, limit: int = 50, offset: int = 0, batch_id: str | None = None,
        violation_type: str | None = None, severity: str | None = None,
    ) -> list[dict]: ...
    async def count_audits(self) -> int: ...
    async def get_audit(self, case_id: str) -> dict | None: ...

    # ---------- feedback ----------
    async def add_feedback(
        self, case_id: str, violation_index: int, verdict: str, comment: str | None,
    ) -> dict: ...
    async def list_feedback(self, limit: int = 100) -> list[dict]: ...

    # ---------- batches ----------
    async def create_batch(self, total: int, source: str) -> str: ...
    async def update_batch(self, batch_id: str, **updates) -> None: ...
    async def increment_batch(self, batch_id: str, failed: bool = False) -> None: ...
    async def get_batch(self, batch_id: str) -> dict | None: ...
    async def list_batches(self, limit: int = 20) -> list[dict]: ...

    # ---------- stats ----------
    async def stats(self) -> dict: ...
    async def regulation_stats(self) -> dict: ...

    # ---------- settlements (F9-F13 claims data) ----------
    async def set_settlements(self, claims: list[dict], source: str | None = None) -> None: ...
    async def list_settlements(
        self, org_id: str | None = None, visit_type: str | None = None,
        limit: int = 10000,
    ) -> list[dict]: ...
    async def claims_count(self) -> int: ...

    # ---------- leads (F9/F10/F11/F12 output) ----------
    async def replace_leads(self, leads: list[dict], module: str | None = None) -> None: ...
    async def list_leads(
        self, module: str | None = None, lead_type: str | None = None,
        min_score: float = 0.0, limit: int = 100,
    ) -> list[dict]: ...

    # ---------- risk flags (F13) ----------
    async def replace_risk_flags(self, flags: list[dict]) -> None: ...
    async def list_risk_flags(self, limit: int = 100) -> list[dict]: ...

    # ---------- promoted rules (F12) ----------
    async def add_promoted_rule(self, rule: dict) -> None: ...
    async def list_promoted_rules(self, limit: int = 100) -> list[dict]: ...
    async def clear_regulation_data(self) -> None: ...

    # ---------- maintenance (seed / migration) ----------
    async def save_audit_record(self, record: dict) -> None: ...
    async def clear_all(self) -> dict: ...


class AuditStore:
    def __init__(self, path: str = "audit_store.json"):
        self.path = Path(path)
        self.audits: dict[str, dict] = {}
        self.feedback: list[dict] = []
        self.batches: dict[str, dict] = {}
        self.settlements: list[dict] = []      # F9-F13 claims data
        self.settlement_source: str = "demo"   # demo(演示) | import(上传CSV) | manual(手动录入)
        self.leads: list[dict] = []            # mined leads (F9/F10/F11/F12)
        self.risk_flags: list[dict] = []       # risk indicators (F13)
        self.promoted_rules: list[dict] = []   # F12 self-evolved rules
        self._lock = asyncio.Lock()
        self._load()

    def _load(self):
        if not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.audits = data.get("audits", {})
            self.feedback = data.get("feedback", [])
            self.batches = data.get("batches", {})
            self.settlements = data.get("settlements", [])
            self.settlement_source = data.get("settlement_source", "demo")
            self.leads = data.get("leads", [])
            self.risk_flags = data.get("risk_flags", [])
            self.promoted_rules = data.get("promoted_rules", [])
            logger.info(
                f"[store] loaded {len(self.audits)} audits, "
                f"{len(self.feedback)} feedback, {len(self.batches)} batches, "
                f"{len(self.settlements)} settlements"
            )
        except Exception as e:
            logger.warning(f"[store] load failed: {e}; starting fresh")

    def _persist_sync(self):
        data = {
            "audits": self.audits,
            "feedback": self.feedback,
            "batches": self.batches,
            "settlements": self.settlements,
            "settlement_source": self.settlement_source,
            "leads": self.leads,
            "risk_flags": self.risk_flags,
            "promoted_rules": self.promoted_rules,
        }
        text = json.dumps(data, ensure_ascii=False, indent=2, default=str)
        self.path.write_text(text, encoding="utf-8")

    async def _persist(self):
        await asyncio.to_thread(self._persist_sync)

    # ---------- audits ----------

    async def save_audit(
        self,
        report: AuditReport,
        batch_id: str | None = None,
    ):
        await self.save_audit_record({
            "case_id": report.case_id,
            "audited_at": _now(),
            "violations_count": len(report.violations),
            "total_amount_cny": report.total_estimated_amount_cny,
            "duration_ms": report.audit_duration_ms,
            "batch_id": batch_id,
            "violations": [v.model_dump() for v in report.violations],
            "prescription": report.prescription.model_dump(),
        })

    async def save_audit_record(self, record: dict) -> None:
        """Upsert a pre-built audit dict (used by seed / migration to preserve
        original timestamps + batch linkage)."""
        async with self._lock:
            self.audits[record["case_id"]] = record
            await self._persist()

    async def list_audits(
        self,
        limit: int = 50,
        offset: int = 0,
        batch_id: str | None = None,
        violation_type: str | None = None,
        severity: str | None = None,
    ) -> list[dict]:
        items = list(self.audits.values())
        if batch_id:
            items = [a for a in items if a.get("batch_id") == batch_id]
        if violation_type:
            items = [
                a for a in items
                if any(v.get("type") == violation_type for v in a.get("violations", []))
            ]
        if severity:
            items = [
                a for a in items
                if any(v.get("severity") == severity for v in a.get("violations", []))
            ]
        items.sort(key=lambda a: a.get("audited_at", ""), reverse=True)
        return items[offset:offset + limit]

    async def count_audits(self) -> int:
        return len(self.audits)

    async def get_audit(self, case_id: str) -> dict | None:
        return self.audits.get(case_id)

    # ---------- feedback ----------

    async def add_feedback(
        self,
        case_id: str,
        violation_index: int,
        verdict: str,
        comment: str | None,
    ) -> dict:
        async with self._lock:
            item = {
                "id": uuid4().hex[:12],
                "case_id": case_id,
                "violation_index": violation_index,
                "verdict": verdict,
                "comment": comment,
                "created_at": _now(),
            }
            self.feedback.append(item)
            await self._persist()
            return item

    async def list_feedback(self, limit: int = 100) -> list[dict]:
        return list(reversed(self.feedback))[:limit]

    # ---------- batches ----------

    async def create_batch(self, total: int, source: str) -> str:
        batch_id = uuid4().hex[:8]
        async with self._lock:
            self.batches[batch_id] = {
                "id": batch_id,
                "total": total,
                "processed": 0,
                "failed": 0,
                "status": "queued",
                "source": source,
                "created_at": _now(),
                "completed_at": None,
            }
            await self._persist()
        return batch_id

    async def update_batch(self, batch_id: str, **updates):
        async with self._lock:
            if batch_id not in self.batches:
                return
            self.batches[batch_id].update(updates)
            await self._persist()

    async def increment_batch(self, batch_id: str, failed: bool = False):
        async with self._lock:
            b = self.batches.get(batch_id)
            if not b:
                return
            b["processed"] = b.get("processed", 0) + 1
            if failed:
                b["failed"] = b.get("failed", 0) + 1
            if b["processed"] >= b.get("total", 0):
                b["status"] = "done"
                b["completed_at"] = _now()
            else:
                b["status"] = "running"
            await self._persist()

    async def get_batch(self, batch_id: str) -> dict | None:
        return self.batches.get(batch_id)

    async def list_batches(self, limit: int = 20) -> list[dict]:
        items = list(self.batches.values())
        items.sort(key=lambda b: b.get("created_at", ""), reverse=True)
        return items[:limit]

    # ---------- stats ----------

    async def stats(self) -> dict:
        from app.services.storage.aggregates import compute_stats

        return compute_stats(list(self.audits.values()))

    async def regulation_stats(self) -> dict:
        """Aggregated regulation KPIs for the dashboard (F9-F13 view)."""
        from app.services.storage.aggregates import compute_regulation_stats

        return compute_regulation_stats(self.settlements, self.leads, self.risk_flags)

    # ---------- settlements (F9-F13 claims data) ----------

    async def set_settlements(self, claims: list[dict], source: str | None = None):
        async with self._lock:
            self.settlements = claims
            if source is not None:
                self.settlement_source = source
            await self._persist()

    async def list_settlements(
        self, org_id: str | None = None, visit_type: str | None = None,
        limit: int = 10000,
    ) -> list[dict]:
        items = self.settlements
        if org_id:
            items = [s for s in items if s.get("org_id") == org_id]
        if visit_type:
            items = [s for s in items if s.get("visit_type") == visit_type]
        return items[:limit]

    async def claims_count(self) -> int:
        return len(self.settlements)

    # ---------- leads (F9/F10/F11/F12 output) ----------

    async def replace_leads(self, leads: list[dict], module: str | None = None):
        async with self._lock:
            if module:
                self.leads = [l for l in self.leads if l.get("module") != module]
            self.leads.extend(leads)
            # keep newest first, cap
            self.leads = self.leads[-5000:]
            await self._persist()

    async def list_leads(
        self, module: str | None = None, lead_type: str | None = None,
        min_score: float = 0.0, limit: int = 100,
    ) -> list[dict]:
        items = [
            l for l in self.leads
            if (not module or l.get("module") == module)
            and (not lead_type or l.get("lead_type") == lead_type)
            and (l.get("risk_score", 0) >= min_score)
        ]
        items.sort(key=lambda l: l.get("risk_score", 0), reverse=True)
        return items[:limit]

    # ---------- risk flags (F13) ----------

    async def replace_risk_flags(self, flags: list[dict]):
        async with self._lock:
            self.risk_flags = flags
            await self._persist()

    async def list_risk_flags(self, limit: int = 100) -> list[dict]:
        items = sorted(
            self.risk_flags, key=lambda f: f.get("risk_score", 0), reverse=True
        )
        return items[:limit]

    # ---------- promoted rules (F12) ----------

    async def add_promoted_rule(self, rule: dict):
        async with self._lock:
            self.promoted_rules.append(rule)
            await self._persist()

    async def list_promoted_rules(self, limit: int = 100) -> list[dict]:
        return list(reversed(self.promoted_rules))[:limit]

    async def clear_regulation_data(self):
        async with self._lock:
            self.settlements.clear()
            self.leads.clear()
            self.risk_flags.clear()
            self.promoted_rules.clear()
            await self._persist()

    async def clear_all(self) -> dict:
        async with self._lock:
            counts = {
                "audits": len(self.audits),
                "feedback": len(self.feedback),
                "batches": len(self.batches),
                "settlements": len(self.settlements),
            }
            self.audits.clear()
            self.feedback.clear()
            self.batches.clear()
            self.settlements.clear()
            self.leads.clear()
            self.risk_flags.clear()
            self.promoted_rules.clear()
            await self._persist()
            return counts


_store: StoreProtocol | None = None


def get_store() -> StoreProtocol:
    """Return the process-wide store, typed as the interface.

    Callers depend on ``StoreProtocol``, not the concrete backend — so the
    JSON↔Postgres swap (STORE_BACKEND) is contained entirely here.
    """
    global _store
    if _store is None:
        from app.config import settings

        backend = (settings.store_backend or "json").lower()
        if backend == "postgres":
            from app.services.storage.postgres_store import PostgresStore

            _store = PostgresStore(settings.database_url)
            logger.info("[store] backend=postgres")
        else:
            _store = AuditStore(
                getattr(settings, "audit_store_path", "audit_store.json")
            )
            logger.info("[store] backend=json")
    return _store


async def init_store() -> None:
    """Backend bring-up at app startup (create pool/tables for postgres; no-op
    for json). Called from the FastAPI lifespan."""
    from app.config import settings

    if (settings.store_backend or "json").lower() == "postgres":
        from app.services.storage.postgres_store import init_postgres

        await init_postgres(
            settings.database_url,
            echo=settings.db_echo,
            create_tables=settings.auto_create_tables,
        )
    # touch the singleton so failures surface at startup, not first request
    get_store()


async def shutdown_store() -> None:
    """Backend teardown at app shutdown (dispose pool for postgres; no-op for json)."""
    from app.config import settings

    if (settings.store_backend or "json").lower() == "postgres":
        from app.services.storage.postgres_store import shutdown_postgres

        await shutdown_postgres()


def reset_store() -> None:
    """Drop the cached singleton (used by tests to switch backends)."""
    global _store
    _store = None
