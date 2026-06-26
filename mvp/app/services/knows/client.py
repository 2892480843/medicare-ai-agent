import asyncio
from itertools import cycle

import httpx
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from app.config import settings
from app.core.exceptions import (
    KnowsAPIError,
    KnowsRateLimitError,
    KnowsTimeoutError,
)
from app.core.logger import logger
from app.core.resilience import CircuitOpenError, knows_breaker
from app.models.evidence import Evidence, EvidenceSource

from .cache import EvidenceCache

# Map our internal method names → real KnowS API endpoint paths.
# (verified against https://developers.nullht.com/api/reference on 2026-06-25)
_ENDPOINTS: dict[str, str] = {
    "drug_label": "/evidences/ai_search_package_insert",
    "guide": "/evidences/ai_search_guide",
    "paper_en": "/evidences/ai_search_paper_en",
    "paper_cn": "/evidences/ai_search_paper_cn",
    "trial": "/evidences/ai_search_trial",
    "meeting": "/evidences/ai_search_meeting",
}


class KnowsClient:
    """KnowS Evidence Search API wrapper (real API: api.nullht.com/v1).

    Real API shape (per developer docs, verified live):
      - base_url ends with /v1
      - POST {base}/evidences/ai_search_<kind>  with body {"query": "..."}
      - Auth: Authorization: Bearer <key>
      - Response: {"question_id": "...", "evidences": [ {id,title,abstract,has_pdf,...} ]}
      - No snippet/url/score fields; we map title→title, abstract→snippet.

    Design highlights:
      - Multi-key round-robin to scale past per-key rate limit
      - Redis cache (24h TTL) reduces live API traffic
      - tenacity retry with exponential backoff on 429 / timeouts
      - Safe wrapper returns empty list rather than raising, so the Judge can
        mark needs_review instead of failing the whole audit
    """

    def __init__(self):
        keys = settings.knows_key_list or [""]
        self._key_pool = cycle(keys)
        self._cache = EvidenceCache()
        self._semaphores: dict[str, asyncio.Semaphore] = {
            k: asyncio.Semaphore(settings.knows_qps_per_key) for k in keys
        }
        self._client = httpx.AsyncClient(
            base_url=settings.knows_api_base,
            timeout=settings.knows_timeout_seconds,
        )

    async def aclose(self):
        await self._client.aclose()
        await self._cache.aclose()

    def _next_key(self) -> str:
        return next(self._key_pool)

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=0.5, max=4),
        retry=retry_if_exception_type((KnowsRateLimitError, KnowsTimeoutError)),
        reraise=True,
    )
    async def _post(self, endpoint: str, payload: dict) -> dict:
        cache_key = EvidenceCache.make_key(endpoint, payload)
        cached = await self._cache.get(cache_key)
        if cached is not None:
            logger.debug(f"KnowS cache HIT {endpoint}")
            return cached

        key = self._next_key()
        sem = self._semaphores.setdefault(
            key, asyncio.Semaphore(settings.knows_qps_per_key)
        )
        async with sem:
            try:
                resp = await self._client.post(
                    endpoint,
                    json=payload,
                    headers={"Authorization": f"Bearer {key}"} if key else {},
                )
            except httpx.TimeoutException as e:
                raise KnowsTimeoutError(str(e)) from e
            except httpx.HTTPError as e:
                raise KnowsAPIError(str(e)) from e

            if resp.status_code == 429:
                suffix = key[-4:] if key else "(anon)"
                logger.warning(f"KnowS 429 on key=…{suffix}, rotating")
                raise KnowsRateLimitError("rate limited")
            if resp.status_code >= 500:
                raise KnowsAPIError(f"server error {resp.status_code}")
            if resp.status_code == 401 or resp.status_code == 403:
                logger.error(f"KnowS auth failed {resp.status_code}: {resp.text[:200]}")
                raise KnowsAPIError(f"auth error {resp.status_code}")
            if resp.status_code >= 400:
                raise KnowsAPIError(
                    f"client error {resp.status_code}: {resp.text[:200]}"
                )

            data = resp.json()
            await self._cache.set(cache_key, data)
            return data

    async def _safe_search(
        self, kind: str, query: str, limit: int = 5
    ) -> list[Evidence]:
        endpoint = _ENDPOINTS.get(kind)
        if not endpoint:
            logger.warning(f"unknown KnowS kind: {kind}")
            return []
        try:
            # circuit breaker: once KnowS has failed fail_max times, skip the
            # call entirely (fast-fail) — the Judge then marks needs_review.
            data = await knows_breaker.call(self._post, endpoint, {"query": query})
        except CircuitOpenError as e:
            logger.warning(f"[knows] circuit open, skip {kind}: {e}")
            return []
        except KnowsAPIError as e:
            logger.warning(
                f"KnowS unavailable for {kind} ({e}); returning empty list"
            )
            return []
        return self._to_evidences(data, kind, limit=limit)

    async def search_drug_label(
        self, drug: str, query: str | None = None
    ) -> list[Evidence]:
        return await self._safe_search(
            "drug_label", query or f"{drug} 适应症 用法用量 禁忌"
        )

    async def search_guide(self, query: str, limit: int = 5) -> list[Evidence]:
        return await self._safe_search("guide", query, limit=limit)

    async def search_paper_en(self, query: str, limit: int = 5) -> list[Evidence]:
        return await self._safe_search("paper_en", query, limit=limit)

    async def search_paper_cn(self, query: str, limit: int = 5) -> list[Evidence]:
        return await self._safe_search("paper_cn", query, limit=limit)

    async def search_trial(self, query: str, limit: int = 5) -> list[Evidence]:
        return await self._safe_search("trial", query, limit=limit)

    async def search_meeting(self, query: str, limit: int = 5) -> list[Evidence]:
        """会议/共识证据 (学术会议摘要、专家共识) — 新型用法的循证补充。"""
        return await self._safe_search("meeting", query, limit=limit)

    @staticmethod
    def _to_evidences(
        data: dict, source: EvidenceSource, limit: int = 5
    ) -> list[Evidence]:
        """Convert the real KnowS response into Evidence objects.

        Real items look like: {id, title, abstract?, has_pdf, publish_date?, ...}
        We map: title→title, abstract→snippet (truncated). KnowS returns no URL
        or relevance score, so url stays None and relevance 0.0; the full raw
        item is preserved on Evidence.raw for the report/debug views.
        """
        items = data.get("evidences", []) or []
        out: list[Evidence] = []
        for item in items[:limit]:
            abstract = item.get("abstract") or ""
            out.append(Evidence(
                source=source,
                title=item.get("title", "") or "",
                snippet=abstract[:600],
                url=None,
                relevance=0.0,
                raw=item,
            ))
        return out
