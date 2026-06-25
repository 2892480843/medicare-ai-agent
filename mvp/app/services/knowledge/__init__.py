"""Knowledge layer (P3) — embeddings + pgvector case index + 监管飞轮."""
from __future__ import annotations

from .embedder import Embedder, HashingEmbedder, get_embedder
from .flywheel import Flywheel, build_fewshot_block
from .vector_store import PgVectorStore, ensure_schema

__all__ = [
    "Embedder",
    "HashingEmbedder",
    "get_embedder",
    "Flywheel",
    "build_fewshot_block",
    "PgVectorStore",
    "ensure_schema",
]
