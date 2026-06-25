"""Claude Vision-based OCR.

Why Vision LLM over PaddleOCR for this MVP:
- Single dependency (anthropic, already required)
- No 200MB+ model download
- Handles handwritten prescriptions, table layouts, mixed CJK + numbers well
- Same model already used for parsing → consistent downstream behavior

For a production deployment that needs to stay on-prem, swap this with PaddleOCR.
"""
import base64

import anthropic

from app.config import settings
from app.core.exceptions import EvidenceSentinelError
from app.core.logger import logger

_OCR_PROMPT = """请把图中的处方/病历内容**逐字**提取为纯文本，要求：
1. 保持原始换行与缩进
2. 不要解释、不要总结、不要补全
3. 看不清的字用 `[?]` 占位
4. 表格用 `|` 分隔列
5. 仅输出文本本身，不要任何前后说明
"""

_client: anthropic.AsyncAnthropic | None = None


def _get_client() -> anthropic.AsyncAnthropic:
    global _client
    if _client is None:
        kwargs: dict = {"api_key": settings.llm_api_key}
        if getattr(settings, "llm_base_url", ""):
            kwargs["base_url"] = settings.llm_base_url
        _client = anthropic.AsyncAnthropic(**kwargs)
    return _client


async def ocr_image(image_bytes: bytes, mime: str = "image/jpeg") -> str:
    if not image_bytes:
        raise EvidenceSentinelError("empty image")
    b64 = base64.b64encode(image_bytes).decode()
    try:
        message = await _get_client().messages.create(
            model=settings.llm_model,
            max_tokens=2048,
            messages=[{
                "role": "user",
                "content": [
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": mime,
                            "data": b64,
                        },
                    },
                    {"type": "text", "text": _OCR_PROMPT},
                ],
            }],
        )
        text = message.content[0].text.strip()
        logger.info(f"OCR extracted {len(text)} chars from {mime}")
        return text
    except Exception as e:
        logger.error(f"OCR failed: {e}")
        raise EvidenceSentinelError(f"OCR failed: {e}")
