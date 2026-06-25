"""One-time JSON → PostgreSQL data migration (演进方案 §3.1 step 4).

Reads the existing audit_store.json into memory and copies every record into
the Postgres tables, preserving ids / timestamps. Idempotent: re-running skips
rows that already exist (ON CONFLICT DO NOTHING).

    cd mvp && python -m app.services.storage.migrate_json_to_pg \
        [--json audit_store.json] [--db postgresql+asyncpg://...]
"""
from __future__ import annotations

import argparse
import asyncio

from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.config import settings
from app.services.storage import postgres_store as pg
from app.services.storage.store import AuditStore


async def _copy(conn, table, rows: list[dict], pk):
    """Insert rows, skipping PK conflicts. Returns inserted count."""
    n = 0
    for row in rows:
        stmt = pg_insert(table).values(**row).on_conflict_do_nothing(index_elements=[pk])
        res = await conn.execute(stmt)
        n += res.rowcount or 0
    return n


async def migrate(json_path: str, db_url: str) -> dict:
    src = AuditStore(json_path)  # loads the JSON file into memory
    await pg.init_postgres(db_url)
    summary: dict[str, int] = {}
    async with pg._engine.begin() as conn:  # noqa: SLF001 (migration utility)
        summary["audits"] = await _copy(conn, pg.audits, [
            {
                "case_id": cid,
                "audited_at": a.get("audited_at", ""),
                "violations_count": a.get("violations_count", 0),
                "total_amount_cny": a.get("total_amount_cny", 0) or 0.0,
                "duration_ms": a.get("duration_ms", 0) or 0,
                "batch_id": a.get("batch_id"),
                "data": a,
            }
            for cid, a in src.audits.items()
        ], pg.audits.c.case_id)

        summary["feedback"] = await _copy(conn, pg.feedback, [
            {
                "id": f.get("id"),
                "case_id": f.get("case_id"),
                "violation_index": f.get("violation_index", 0),
                "verdict": f.get("verdict", ""),
                "comment": f.get("comment"),
                "created_at": f.get("created_at", ""),
            }
            for f in src.feedback
        ], pg.feedback.c.id)

        summary["batches"] = await _copy(conn, pg.batches, [
            {"id": bid, "created_at": b.get("created_at", ""), "data": b}
            for bid, b in src.batches.items()
        ], pg.batches.c.id)

        summary["settlements"] = await _copy(conn, pg.settlements, [
            {
                "claim_id": c.get("claim_id"),
                "org_id": c.get("org_id"),
                "visit_type": c.get("visit_type"),
                "visit_date": c.get("visit_date"),
                "fraud_tag": c.get("fraud_tag"),
                "data": c,
            }
            for c in src.settlements
        ], pg.settlements.c.claim_id)

        summary["leads"] = await _copy(conn, pg.leads, [
            {
                "id": l.get("id"),
                "module": l.get("module"),
                "lead_type": l.get("lead_type"),
                "risk_score": l.get("risk_score", 0.0) or 0.0,
                "data": l,
            }
            for l in src.leads
        ], pg.leads.c.id)

        summary["risk_flags"] = await _copy(conn, pg.risk_flags, [
            {"id": f.get("id"), "risk_score": f.get("risk_score", 0.0) or 0.0, "data": f}
            for f in src.risk_flags
        ], pg.risk_flags.c.id)

        # promoted_rules: autoincrement PK → plain insert
        if src.promoted_rules:
            await conn.execute(pg.promoted_rules.insert(), [
                {"created_at": r.get("detected_at", ""), "data": r}
                for r in src.promoted_rules
            ])
            summary["promoted_rules"] = len(src.promoted_rules)

    await pg.shutdown_postgres()
    return summary


def main() -> None:
    ap = argparse.ArgumentParser(description="Migrate audit_store.json → PostgreSQL")
    ap.add_argument("--json", default=settings.audit_store_path)
    ap.add_argument("--db", default=settings.database_url)
    args = ap.parse_args()
    result = asyncio.run(migrate(args.json, args.db))
    print("迁移完成（新增行数）:")
    for k, v in result.items():
        print(f"  {k:14s} {v}")


if __name__ == "__main__":
    main()
