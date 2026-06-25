from fastapi import APIRouter, File, HTTPException, UploadFile

from app.core.exceptions import EvidenceSentinelError
from app.services.ocr.vision_ocr import ocr_image

router = APIRouter(prefix="/ocr", tags=["ocr"])

_ALLOWED = {"image/jpeg", "image/png", "image/webp"}
_MAX_BYTES = 5 * 1024 * 1024


@router.post("/extract")
async def extract(file: UploadFile = File(...)) -> dict:
    if file.content_type not in _ALLOWED:
        raise HTTPException(415, f"unsupported content-type: {file.content_type}")
    data = await file.read()
    if len(data) > _MAX_BYTES:
        raise HTTPException(413, f"image exceeds {_MAX_BYTES // (1024 * 1024)} MB")
    try:
        text = await ocr_image(data, mime=file.content_type)
    except EvidenceSentinelError as e:
        # Most often: the configured LLM (e.g. DeepSeek text models) does not
        # support image inputs. Surface a clear, actionable error.
        raise HTTPException(
            400,
            "OCR 失败：当前 LLM 可能不支持图片识别。"
            "如需 OCR，请配置支持 vision 的模型（如 Claude），"
            f"原始错误: {e}",
        )
    except Exception as e:
        raise HTTPException(500, f"OCR failed: {e}")
    return {"text": text, "bytes": len(data)}
