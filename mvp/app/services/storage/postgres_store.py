"""PostgreSQL backend implementing ``StoreProtocol`` (演进方案 §3.1).

SQLAlchemy 2.0 async Core + asyncpg. Rich payloads live in JSONB ``data``
columns; the few fields used for filtering / sorting / partitioning are
promoted to indexed columns. Dashboard aggregation reuses the same pure
functions as the JSON store (``aggregates.py``) so results never diverge.

Activated by ``STORE_BACKEND=postgres``; the engine is created once at startup
via ``init_postgres()`` (FastAPI lifespan) and disposed by ``shutdown_postgres()``.
"""
from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import (
    Column,
    Float,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    delete,
    func,
    select,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.core.logger import logger
from app.models.audit import AuditReport
from app.services.storage.aggregates import compute_regulation_stats, compute_stats

metadata = MetaData()

# 处方稽核结果（演进方案 §3.1 prescriptions+audits 合一存档）
audits = Table(
    "audits", metadata,
    Column("case_id", String, primary_key=True),
    Column("audited_at", String, index=True),
    Column("violations_count", Integer, default=0),
    Column("total_amount_cny", Float, default=0.0),
    Column("duration_ms", Integer, default=0),
    Column("batch_id", String, nullable=True, index=True),
    Column("data", JSONB),
)

feedback = Table(
    "feedback", metadata,
    Column("id", String, primary_key=True),
    Column("case_id", String, index=True),
    Column("violation_index", Integer),
    Column("verdict", String),
    Column("comment", Text, nullable=True),
    Column("created_at", String, index=True),
)

batches = Table(
    "batches", metadata,
    Column("id", String, primary_key=True),
    Column("created_at", String, index=True),
    Column("data", JSONB),
)

# F9-F13 结算监管
settlements = Table(
    "settlements", metadata,
    Column("claim_id", String, primary_key=True),
    Column("org_id", String, index=True, nullable=True),
    Column("visit_type", String, index=True, nullable=True),
    Column("visit_date", String, index=True, nullable=True),
    Column("fraud_tag", String, index=True, nullable=True),
    Column("data", JSONB),
)

leads = Table(
    "leads", metadata,
    Column("id", String, primary_key=True),
    Column("module", String, index=True, nullable=True),
    Column("lead_type", String, index=True, nullable=True),
    Column("risk_score", Float, index=True, default=0.0),
    Column("data", JSONB),
)

risk_flags = Table(
    "risk_flags", metadata,
    Column("id", String, primary_key=True),
    Column("risk_score", Float, index=True, default=0.0),
    Column("data", JSONB),
)

promoted_rules = Table(
    "promoted_rules", metadata,
    Column("seq", Integer, primary_key=True, autoincrement=True),
    Column("created_at", String),
    Column("data", JSONB),
)


_engine: AsyncEngine | None = None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


async def init_postgres(
    url: str, echo: bool = False, create_tables: bool = True
) -> None:
    """Create the async engine. With create_tables, also create_all (dev). In
    production set AUTO_CREATE_TABLES=false and run `alembic upgrade head`."""
    global _engine
    if _engine is None:
        _engine = create_async_engine(url, echo=echo, pool_pre_ping=True)
    if create_tables:
        async with _engine.begin() as conn:
            await conn.run_sync(metadata.create_all)
        logger.info("[store:pg] engine ready, tables ensured (create_all)")
    else:
        logger.info("[store:pg] engine ready (schema managed by Alembic)")


async def shutdown_postgres() -> None:
    global _engine
    if _engine is not None:
        await _engine.dispose()
        _engine = None


class PostgresStore:
    """``StoreProtocol`` over PostgreSQL. Stateless; uses the module engine."""

    def __init__(self, url: str) -> None:
        self._url = url
        self.settlement_source: str = "demo"   # demo | import | manual (in-memory marker)

    @property
    def _eng(self) -> AsyncEngine:
        if _engine is None:
            raise RuntimeError(
                "PostgresStore used before init_postgres(); "
                "ensure STORE_BACKEND=postgres and the app lifespan ran"
            )
        return _engine

    async def _all_data(self, table: Table) -> list[dict]:
        async with self._eng.connect() as conn:
            rows = await conn.execute(select(table.c.data))
            return [r[0] for r in rows]

    # ---------- audits ----------

    async def save_audit(self, report: AuditReport, batch_id: str | None = None) -> None:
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
        stmt = pg_insert(audits).values(
            case_id=record["case_id"],
            audited_at=record.get("audited_at", ""),
            violations_count=record.get("violations_count", 0),
            total_amount_cny=record.get("total_amount_cny", 0) or 0.0,
            duration_ms=record.get("duration_ms", 0) or 0,
            batch_id=record.get("batch_id"),
            data=record,
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=[audits.c.case_id],
            set_={
                "audited_at": stmt.excluded.audited_at,
                "violations_count": stmt.excluded.violations_count,
                "total_amount_cny": stmt.excluded.total_amount_cny,
                "duration_ms": stmt.excluded.duration_ms,
                "batch_id": stmt.excluded.batch_id,
                "data": stmt.excluded.data,
            },
        )
        async with self._eng.begin() as conn:
            await conn.execute(stmt)

    async def list_audits(
        self,
        limit: int = 50,
        offset: int = 0,
        batch_id: str | None = None,
        violation_type: str | None = None,
        severity: str | None = None,
    ) -> list[dict]:
        q = select(audits.c.data).order_by(audits.c.audited_at.desc())
        if batch_id:
            q = q.where(audits.c.batch_id == batch_id)
        # Fast path: no in-JSON filter → push offset/limit to SQL.
        if not violation_type and not severity:
            q = q.offset(offset).limit(limit)
            async with self._eng.connect() as conn:
                return [r[0] for r in await conn.execute(q)]
        # Filter path: type/severity live inside the violations array → filter
        # in Python over the (batch-scoped) ordered set, then slice.
        async with self._eng.connect() as conn:
            items = [r[0] for r in await conn.execute(q)]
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
        return items[offset:offset + limit]

    async def count_audits(self) -> int:
        async with self._eng.connect() as conn:
            return int((await conn.execute(select(func.count()).select_from(audits))).scalar() or 0)

    async def get_audit(self, case_id: str) -> dict | None:
        async with self._eng.connect() as conn:
            row = (await conn.execute(
                select(audits.c.data).where(audits.c.case_id == case_id)
            )).first()
            return row[0] if row else None

    # ---------- feedback ----------

    async def add_feedback(
        self, case_id: str, violation_index: int, verdict: str, comment: str | None,
    ) -> dict:
        item = {
            "id": uuid4().hex[:12],
            "case_id": case_id,
            "violation_index": violation_index,
            "verdict": verdict,
            "comment": comment,
            "created_at": _now(),
        }
        async with self._eng.begin() as conn:
            await conn.execute(feedback.insert().values(**item))
        return item

    async def list_feedback(self, limit: int = 100) -> list[dict]:
        q = select(
            feedback.c.id, feedback.c.case_id, feedback.c.violation_index,
            feedback.c.verdict, feedback.c.comment, feedback.c.created_at,
        ).order_by(feedback.c.created_at.desc()).limit(limit)
        async with self._eng.connect() as conn:
            return [dict(r._mapping) for r in await conn.execute(q)]

    # ---------- batches ----------

    async def create_batch(self, total: int, source: str) -> str:
        batch_id = uuid4().hex[:8]
        data = {
            "id": batch_id, "total": total, "processed": 0, "failed": 0,
            "status": "queued", "source": source,
            "created_at": _now(), "completed_at": None,
        }
        async with self._eng.begin() as conn:
            await conn.execute(batches.insert().values(
                id=batch_id, created_at=data["created_at"], data=data,
            ))
        return batch_id

    async def update_batch(self, batch_id: str, **updates) -> None:
        async with self._eng.begin() as conn:
            row = (await conn.execute(
                select(batches.c.data).where(batches.c.id == batch_id).with_for_update()
            )).first()
            if not row:
                return
            data = {**row[0], **updates}
            await conn.execute(
                batches.update().where(batches.c.id == batch_id).values(data=data)
            )

    async def increment_batch(self, batch_id: str, failed: bool = False) -> None:
        async with self._eng.begin() as conn:
            row = (await conn.execute(
                select(batches.c.data).where(batches.c.id == batch_id).with_for_update()
            )).first()
            if not row:
                return
            b = dict(row[0])
            b["processed"] = b.get("processed", 0) + 1
            if failed:
                b["failed"] = b.get("failed", 0) + 1
            if b["processed"] >= b.get("total", 0):
                b["status"] = "done"
                b["completed_at"] = _now()
            else:
                b["status"] = "running"
            await conn.execute(
                batches.update().where(batches.c.id == batch_id).values(data=b)
            )

    async def get_batch(self, batch_id: str) -> dict | None:
        async with self._eng.connect() as conn:
            row = (await conn.execute(
                select(batches.c.data).where(batches.c.id == batch_id)
            )).first()
            return row[0] if row else None

    async def list_batches(self, limit: int = 20) -> list[dict]:
        q = select(batches.c.data).order_by(batches.c.created_at.desc()).limit(limit)
        async with self._eng.connect() as conn:
            return [r[0] for r in await conn.execute(q)]

    # ---------- stats ----------

    async def stats(self) -> dict:
        return compute_stats(await self._all_data(audits))

    async def regulation_stats(self) -> dict:
        async with self._eng.connect() as conn:
            claims = [r[0] for r in await conn.execute(select(settlements.c.data))]
            lead_rows = [r[0] for r in await conn.execute(select(leads.c.data))]
            flag_rows = [r[0] for r in await conn.execute(select(risk_flags.c.data))]
        return compute_regulation_stats(claims, lead_rows, flag_rows)

    # ---------- settlements ----------

    async def set_settlements(self, claims: list[dict], source: str | None = None) -> None:
        if source is not None:
            self.settlement_source = source
        by_id: dict[str, dict] = {}
        for c in claims:
            cid = c.get("claim_id") or uuid4().hex
            by_id[cid] = {
                "claim_id": cid,
                "org_id": c.get("org_id"),
                "visit_type": c.get("visit_type"),
                "visit_date": c.get("visit_date"),
                "fraud_tag": c.get("fraud_tag"),
                "data": c,
            }
        rows = list(by_id.values())
        async with self._eng.begin() as conn:
            await conn.execute(delete(settlements))
            if rows:
                stmt = pg_insert(settlements)
                stmt = stmt.on_conflict_do_update(
                    index_elements=[settlements.c.claim_id],
                    set_={
                        "org_id": stmt.excluded.org_id,
                        "visit_type": stmt.excluded.visit_type,
                        "visit_date": stmt.excluded.visit_date,
                        "fraud_tag": stmt.excluded.fraud_tag,
                        "data": stmt.excluded.data,
                    },
                )
                await conn.execute(stmt, rows)

    async def list_settlements(
        self, org_id: str | None = None, visit_type: str | None = None,
        limit: int = 10000,
    ) -> list[dict]:
        q = select(settlements.c.data)
        if org_id:
            q = q.where(settlements.c.org_id == org_id)
        if visit_type:
            q = q.where(settlements.c.visit_type == visit_type)
        q = q.limit(limit)
        async with self._eng.connect() as conn:
            return [r[0] for r in await conn.execute(q)]

    async def claims_count(self) -> int:
        async with self._eng.connect() as conn:
            return int((await conn.execute(select(func.count()).select_from(settlements))).scalar() or 0)

    # ---------- leads ----------

    async def replace_leads(self, leads_: list[dict], module: str | None = None) -> None:
        # JSON store tolerates duplicate lead ids; the PG primary key does not,
        # so dedup by id (last wins) before bulk insert.
        by_id: dict[str, dict] = {}
        for l in leads_:
            lid = l.get("id") or uuid4().hex
            by_id[lid] = {
                "id": lid,
                "module": l.get("module"),
                "lead_type": l.get("lead_type"),
                "risk_score": l.get("risk_score", 0.0) or 0.0,
                "data": l,
            }
        rows = list(by_id.values())
        async with self._eng.begin() as conn:
            if module:
                await conn.execute(delete(leads).where(leads.c.module == module))
            if rows:
                stmt = pg_insert(leads)
                stmt = stmt.on_conflict_do_update(
                    index_elements=[leads.c.id],
                    set_={
                        "module": stmt.excluded.module,
                        "lead_type": stmt.excluded.lead_type,
                        "risk_score": stmt.excluded.risk_score,
                        "data": stmt.excluded.data,
                    },
                )
                await conn.execute(stmt, rows)

    async def list_leads(
        self, module: str | None = None, lead_type: str | None = None,
        min_score: float = 0.0, limit: int = 100,
    ) -> list[dict]:
        q = select(leads.c.data).where(leads.c.risk_score >= min_score)
        if module:
            q = q.where(leads.c.module == module)
        if lead_type:
            q = q.where(leads.c.lead_type == lead_type)
        q = q.order_by(leads.c.risk_score.desc()).limit(limit)
        async with self._eng.connect() as conn:
            return [r[0] for r in await conn.execute(q)]

    # ---------- risk flags ----------

    async def replace_risk_flags(self, flags: list[dict]) -> None:
        by_id: dict[str, dict] = {}
        for f in flags:
            fid = f.get("id") or uuid4().hex
            by_id[fid] = {
                "id": fid,
                "risk_score": f.get("risk_score", 0.0) or 0.0,
                "data": f,
            }
        rows = list(by_id.values())
        async with self._eng.begin() as conn:
            await conn.execute(delete(risk_flags))
            if rows:
                stmt = pg_insert(risk_flags)
                stmt = stmt.on_conflict_do_update(
                    index_elements=[risk_flags.c.id],
                    set_={
                        "risk_score": stmt.excluded.risk_score,
                        "data": stmt.excluded.data,
                    },
                )
                await conn.execute(stmt, rows)

    async def list_risk_flags(self, limit: int = 100) -> list[dict]:
        q = select(risk_flags.c.data).order_by(risk_flags.c.risk_score.desc()).limit(limit)
        async with self._eng.connect() as conn:
            return [r[0] for r in await conn.execute(q)]

    # ---------- promoted rules ----------

    async def add_promoted_rule(self, rule: dict) -> None:
        async with self._eng.begin() as conn:
            await conn.execute(promoted_rules.insert().values(created_at=_now(), data=rule))

    async def list_promoted_rules(self, limit: int = 100) -> list[dict]:
        q = select(promoted_rules.c.data).order_by(promoted_rules.c.seq.desc()).limit(limit)
        async with self._eng.connect() as conn:
            return [r[0] for r in await conn.execute(q)]

    async def clear_regulation_data(self) -> None:
        async with self._eng.begin() as conn:
            await conn.execute(delete(settlements))
            await conn.execute(delete(leads))
            await conn.execute(delete(risk_flags))
            await conn.execute(delete(promoted_rules))

    async def clear_all(self) -> dict:
        async with self._eng.begin() as conn:
            counts = {}
            for name, t in (("audits", audits), ("feedback", feedback),
                            ("batches", batches), ("settlements", settlements)):
                counts[name] = int(
                    (await conn.execute(select(func.count()).select_from(t))).scalar() or 0
                )
            for t in (audits, feedback, batches, settlements,
                      leads, risk_flags, promoted_rules):
                await conn.execute(delete(t))
            return counts
