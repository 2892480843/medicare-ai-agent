from fastapi import APIRouter, File, HTTPException, UploadFile

from app.core.exceptions import EvidenceLensError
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
    except EvidenceLensError as e:
        # Most often: OCR_API_KEY / OCR_MODEL not configured, or the chosen model
        # doesn't accept image inputs. Surface a clear, actionable error.
        raise HTTPException(
            400,
            "OCR 失败：请确认已配置支持图片的 DeepSeek 视觉/OCR 模型"
            "（环境变量 OCR_MODEL / OCR_BASE_URL / OCR_API_KEY）。"
            f"原始错误: {e}",
        )
    except Exception as e:
        raise HTTPException(500, f"OCR failed: {e}")
    return {"text": text, "bytes": len(data)}
