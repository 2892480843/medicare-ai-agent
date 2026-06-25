import hashlib
import json

from app.config import settings
from app.core.logger import logger

try:
    import redis.asyncio as aioredis
    _HAS_REDIS = True
except Exception:  # pragma: no cover
    _HAS_REDIS = False


class EvidenceCache:
    """Cache for KnowS API responses (TTL=24h by default).

    Primary backend is Redis. If Redis is unreachable (common in local/dev
    setups without a running server), the cache transparently degrades to an
    in-process dict so the audit pipeline never blocks on the cache layer.
    """

    def __init__(self):
        self._ttl = settings.cache_ttl_seconds
        self._redis = None
        self._fallback: dict[str, str] = {}  # in-process fallback store
        if _HAS_REDIS:
            try:
                self._redis = aioredis.from_url(
                    settings.redis_url, decode_responses=True
                )
            except Exception as e:  # pragma: no cover
                logger.warning(f"redis init failed, using memory cache: {e}")
                self._redis = None
        self._disabled = self._redis is None
        if self._disabled:
            logger.info("[cache] Redis unavailable — using in-process memory cache")

    @staticmethod
    def make_key(endpoint: str, payload: dict) -> str:
        body = json.dumps(payload, sort_keys=True, ensure_ascii=False)
        digest = hashlib.sha256(body.encode("utf-8")).hexdigest()[:16]
        return f"knows:{endpoint}:{digest}"

    async def get(self, key: str) -> dict | None:
        if self._disabled:
            raw = self._fallback.get(key)
            return json.loads(raw) if raw else None
        try:
            raw = await self._redis.get(key)
            return json.loads(raw) if raw else None
        except Exception as e:
            logger.warning(
                f"redis get failed ({e}); switching to in-process cache"
            )
            self._disabled = True
            self._redis = None
            raw = self._fallback.get(key)
            return json.loads(raw) if raw else None

    async def set(self, key: str, value: dict, ttl: int | None = None):
        payload = json.dumps(value, ensure_ascii=False)
        if self._disabled:
            self._fallback[key] = payload
            return
        try:
            await self._redis.set(key, payload, ex=ttl or self._ttl)
        except Exception as e:
            logger.warning(
                f"redis set failed ({e}); switching to in-process cache"
            )
            self._disabled = True
            self._redis = None
            self._fallback[key] = payload

    async def aclose(self):
        if self._redis is not None:
            try:
                await self._redis.aclose()
            except Exception:
                pass
