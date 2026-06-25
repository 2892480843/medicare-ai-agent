"""baseline schema

Creates the full current schema: core store tables (audits / feedback / batches
/ settlements / leads / risk_flags / promoted_rules), the pgvector case index
(case_vectors), and the graph (graph_edges), plus the pgvector extension.

Revision ID: 0001
Revises:
Create Date: 2026-06-26
"""
from alembic import op
import sqlalchemy as sa

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def _metadatas():
    from app.services.knowledge import vector_store as vec
    from app.services.regulation import graph as g
    from app.services.storage import postgres_store as pg

    return pg.metadata, vec._md, g._md


def upgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("CREATE EXTENSION IF NOT EXISTS vector"))
    core, vec, graph = _metadatas()
    core.create_all(bind, checkfirst=True)
    vec.create_all(bind, checkfirst=True)
    graph.create_all(bind, checkfirst=True)


def downgrade() -> None:
    bind = op.get_bind()
    core, vec, graph = _metadatas()
    graph.drop_all(bind, checkfirst=True)
    vec.drop_all(bind, checkfirst=True)
    core.drop_all(bind, checkfirst=True)
