"""Text embedders for the semantic case index (演进方案 §3.2 / P3).

`Embedder` is the seam. The default `HashingEmbedder` is pure-Python (feature
hashing over words + CJK char-bigrams, L2-normalized) — zero ML deps, fully
deterministic, so the whole RAG pipeline (pgvector store, HNSW index, top-K
retrieval, feedback labeling) is testable offline.

For production, swap in a real model (sentence-transformers, or an embedding
API) by implementing `embed()` and selecting it via EMBEDDING_PROVIDER — the
vector store and flywheel don't change. Hashing gives lexical, not semantic,
similarity; it proves the plumbing, not retrieval quality.
"""
from __future__ import annotations

import hashlib
import math
import re
from typing import Protocol

from app.config import settings
from app.core.logger import logger

_TOKEN = re.compile(r"[a-z0-9]+|[一-鿿]")


class Embedder(Protocol):
    dim: int

    def embed(self, text: str) -> list[float]: ...


class HashingEmbedder:
    """Deterministic feature-hashing embedder (no external deps)."""

    def __init__(self, dim: int = 256) -> None:
        self.dim = dim

    def _features(self, text: str) -> list[str]:
        toks = _TOKEN.findall((text or "").lower())
        feats = list(toks)
        # CJK char-bigrams so medical Chinese terms share signal
        cjk = [t for t in toks if "一" <= t <= "鿿"]
        feats += [cjk[i] + cjk[i + 1] for i in range(len(cjk) - 1)]
        return feats

    def embed(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        for f in self._features(text):
            h = int(hashlib.md5(f.encode("utf-8")).hexdigest(), 16)
            idx = h % self.dim
            sign = 1.0 if (h >> 7) & 1 else -1.0
            vec[idx] += sign
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]


_embedder: Embedder | None = None


def get_embedder() -> Embedder:
    global _embedder
    if _embedder is None:
        provider = (settings.embedding_provider or "hashing").lower()
        # future: provider == "api" / "sentence-transformers"
        _embedder = HashingEmbedder(dim=settings.embedding_dim)
        logger.info(f"[embedder] provider={provider} dim={settings.embedding_dim}")
    return _embedder
