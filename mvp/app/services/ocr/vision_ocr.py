"""图片 OCR —— 走 OpenAI 兼容接口调用支持图片输入的 DeepSeek 视觉/OCR 模型。

与文本模型解耦：文本走 llm_model（DeepSeek 的 Anthropic 兼容端点），OCR 单独配置
ocr_model / ocr_base_url / ocr_api_key，可指向 DeepSeek 官方视觉模型、DeepInfra 托管的
DeepSeek-OCR，或自托管 vLLM/Ollama（离线场景换 base_url 即可）。请求体是标准 OpenAI
chat/completions + image_url(base64 data-uri)，对绝大多数视觉模型通用。
"""
import base64

import httpx

from app.config import settings
from app.core.exceptions import EvidenceLensError
from app.core.logger import logger

_OCR_PROMPT = """请把图中的处方/病历内容**逐字**提取为纯文本，要求：
1. 保持原始换行与缩进
2. 不要解释、不要总结、不要补全
3. 看不清的字用 `[?]` 占位
4. 表格用 `|` 分隔列
5. 仅输出文本本身，不要任何前后说明
"""


async def ocr_image(image_bytes: bytes, mime: str = "image/jpeg") -> str:
    if not image_bytes:
        raise EvidenceLensError("empty image")

    api_key = settings.ocr_api_key or settings.llm_api_key
    if not api_key:
        raise EvidenceLensError(
            "OCR 未配置 key：请设置环境变量 OCR_API_KEY（或复用 LLM_API_KEY）"
        )
    base_url = (settings.ocr_base_url or "https://api.deepseek.com/v1").rstrip("/")
    b64 = base64.b64encode(image_bytes).decode()

    payload = {
        "model": settings.ocr_model,
        "max_tokens": 2048,
        "temperature": 0,
        "messages": [{
            "role": "user",
            "content": [
                {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
                {"type": "text", "text": _OCR_PROMPT},
            ],
        }],
    }

    try:
        async with httpx.AsyncClient(timeout=60) as client:
            resp = await client.post(
                f"{base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )
            resp.raise_for_status()
            data = resp.json()
        text = (data["choices"][0]["message"]["content"] or "").strip()
        logger.info(f"OCR extracted {len(text)} chars via {settings.ocr_model} ({mime})")
        return text
    except httpx.HTTPStatusError as e:
        body = e.response.text[:300]
        logger.error(f"OCR HTTP {e.response.status_code}: {body}")
        raise EvidenceLensError(f"OCR HTTP {e.response.status_code}: {body}")
    except EvidenceLensError:
        raise
    except Exception as e:
        logger.error(f"OCR failed: {e}")
        raise EvidenceLensError(f"OCR failed: {e}")
