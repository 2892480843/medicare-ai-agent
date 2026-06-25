"""Serve objects from the object store (P9) — e.g. archived report PDFs."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

from app.services.storage.object_store import get_object_store

router = APIRouter(prefix="/files", tags=["files"])

_MEDIA = {
    ".pdf": "application/pdf",
    ".html": "text/html; charset=utf-8",
    ".json": "application/json",
    ".csv": "text/csv; charset=utf-8",
}


@router.get("/{key:path}")
async def get_file(key: str) -> Response:
    data = get_object_store().get(key)
    if data is None:
        raise HTTPException(404, f"object not found: {key}")
    ext = "." + key.rsplit(".", 1)[-1] if "." in key else ""
    return Response(content=data, media_type=_MEDIA.get(ext, "application/octet-stream"))
