import json

import anthropic

from app.config import settings
from app.core.exceptions import LLMError
from app.core.logger import logger
from app.core.resilience import CircuitOpenError, llm_breaker

_client: anthropic.AsyncAnthropic | None = None


def _get_client() -> anthropic.AsyncAnthropic:
    global _client
    if _client is None:
        kwargs: dict = {"api_key": settings.llm_api_key}
        # Allow pointing the Anthropic SDK at a compatible endpoint
        # (e.g. DeepSeek's Anthropic-compatible API at api.deepseek.com/anthropic).
        if getattr(settings, "llm_base_url", ""):
            kwargs["base_url"] = settings.llm_base_url
        _client = anthropic.AsyncAnthropic(**kwargs)
    return _client


def _strip_code_fences(text: str) -> str:
    if not text.startswith("```"):
        return text
    nl = text.find("\n")
    if nl != -1:
        text = text[nl + 1:]
    if text.endswith("```"):
        text = text[:-3].rstrip()
    return text


async def llm_complete(prompt: str, response_format: str = "text") -> str:
    system = ""
    if response_format == "json":
        system = (
            "You MUST respond with a single valid JSON object only. "
            "No prose, no markdown fences."
        )
    async def _create():
        return await _get_client().messages.create(
            model=settings.llm_model,
            max_tokens=settings.llm_max_tokens,
            system=system,
            messages=[{"role": "user", "content": prompt}],
        )

    try:
        # circuit breaker: after N consecutive failures, fast-fail instead of
        # hanging on a dead endpoint — the orchestrator then degrades to rules.
        message = await llm_breaker.call(_create)
        text = message.content[0].text.strip()
        if response_format == "json":
            text = _strip_code_fences(text)
        return text
    except CircuitOpenError as e:
        logger.warning(f"[llm] circuit open, fast-fail: {e}")
        raise LLMError(f"llm circuit open: {e}")
    except Exception as e:
        logger.error(f"LLM call failed: {e}")
        raise LLMError(str(e))


async def llm_complete_json(prompt: str) -> dict:
    raw = await llm_complete(prompt, response_format="json")
    try:
        return json.loads(raw)
    except json.JSONDecodeError as e:
        logger.error(f"LLM returned invalid JSON head: {raw[:300]}")
        raise LLMError(f"Invalid JSON: {e}")
