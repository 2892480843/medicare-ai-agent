"""pgvector case index (演进方案 §3.2 / P3).

One row per audited case: embedding + source text + auditor verdict label. HNSW
cosine index for fast Top-K similarity. Lives in the same Postgres as the store,
so it only activates with STORE_BACKEND=postgres.
"""
from __future__ import annotations

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Column,
    Index,
    MetaData,
    String,
    Table,
    Text,
    func,
    select,
)
from sqlalchemy import text as sqltext
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.config import settings
from app.core.logger import logger

_DIM = settings.embedding_dim
_md = MetaData()

case_vectors = Table(
    "case_vectors", _md,
    Column("case_id", String, primary_key=True),
    Column("embedding", Vector(_DIM)),
    Column("text", Text),
    Column("verdict", String, nullable=True),   # auditor feedback label (F7)
    Column("meta", JSONB),
)
Index(
    "case_vectors_hnsw",
    case_vectors.c.embedding,
    postgresql_using="hnsw",
    postgresql_ops={"embedding": "vector_cosine_ops"},
)


def _engine():
    from app.services.storage import postgres_store as pg

    if pg._engine is None:  # noqa: SLF001
        raise RuntimeError(
            "vector store needs STORE_BACKEND=postgres (engine not initialized)"
        )
    return pg._engine


async def ensure_schema() -> None:
    eng = _engine()
    async with eng.begin() as conn:
        await conn.execute(sqltext("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.run_sync(_md.create_all)
    logger.info(f"[vector] case_vectors ready (dim={_DIM}, hnsw cosine)")


class PgVectorStore:
    async def upsert(
        self, case_id: str, embedding: list[float], text: str,
        meta: dict | None = None, verdict: str | None = None,
    ) -> None:
        stmt = pg_insert(case_vectors).values(
            case_id=case_id, embedding=embedding, text=text,
            verdict=verdict, meta=meta or {},
        )
        # re-audit refreshes embedding/text/meta but keeps any human verdict label
        stmt = stmt.on_conflict_do_update(
            index_elements=[case_vectors.c.case_id],
            set_={
                "embedding": stmt.excluded.embedding,
                "text": stmt.excluded.text,
                "meta": stmt.excluded.meta,
            },
        )
        async with _engine().begin() as conn:
            await conn.execute(stmt)

    async def label(self, case_id: str, verdict: str) -> None:
        async with _engine().begin() as conn:
            await conn.execute(
                case_vectors.update()
                .where(case_vectors.c.case_id == case_id)
                .values(verdict=verdict)
            )

    async def search(
        self, embedding: list[float], k: int = 3, exclude_case_id: str | None = None
    ) -> list[dict]:
        dist = case_vectors.c.embedding.cosine_distance(embedding).label("dist")
        q = select(
            case_vectors.c.case_id, case_vectors.c.text,
            case_vectors.c.verdict, dist,
        )
        if exclude_case_id:
            q = q.where(case_vectors.c.case_id != exclude_case_id)
        q = q.order_by(dist).limit(k)
        async with _engine().connect() as conn:
            rows = await conn.execute(q)
            return [
                {
                    "case_id": r.case_id,
                    "text": r.text,
                    "verdict": r.verdict,
                    "similarity": round(1.0 - float(r.dist), 4),
                }
                for r in rows
            ]

    async def count(self) -> int:
        async with _engine().connect() as conn:
            return int(
                (await conn.execute(select(func.count()).select_from(case_vectors))).scalar()
                or 0
            )
