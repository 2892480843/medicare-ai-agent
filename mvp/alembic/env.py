"""Alembic environment (P9) — async (asyncpg), URL + metadata from the app.

target_metadata combines the three SQLAlchemy MetaData objects (core store,
pgvector index, graph) so future `alembic revision --autogenerate` sees every
table.
"""
from __future__ import annotations

import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import MetaData, pool
from sqlalchemy.ext.asyncio import async_engine_from_config

from app.config import settings

config = context.config
config.set_main_option("sqlalchemy.url", settings.database_url)
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# combine all table metadatas into one target for autogenerate
from app.services.knowledge import vector_store as _vec  # noqa: E402
from app.services.regulation import graph as _graph  # noqa: E402
from app.services.storage import postgres_store as _pg  # noqa: E402

target_metadata = MetaData()
for _md in (_pg.metadata, _vec._md, _graph._md):
    for _t in _md.tables.values():
        _t.to_metadata(target_metadata)


def _run(connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def _run_async() -> None:
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(_run)
    await connectable.dispose()


def run_migrations_offline() -> None:
    context.configure(
        url=settings.database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(_run_async())
