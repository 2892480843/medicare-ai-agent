"""F5 稽核报告 endpoints.

Formats:
  - json : raw AuditReport (default)
  - html : self-contained HTML report (CJK, print-to-PDF) — primary human export
  - pdf  : hand-built minimal PDF (ASCII summary) — machine-readable archive

Two entry points:
  - POST /reports/render        : render an AuditReport supplied in the body
  - GET  /reports/audit/{id}    : render a previously-stored audit by case_id
"""
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import HTMLResponse, Response

from app.models.audit import AuditReport
from app.services.report.html_render import render_html
from app.services.report.pdf_render import render_pdf_bytes
from app.services.storage.object_store import get_object_store
from app.services.storage.store import get_store

router = APIRouter(prefix="/reports", tags=["reports"])

_VALID_FORMATS = {"json", "html", "pdf"}


def _dispatch(audit_dict_or_model, fmt: str, *, filename_stem: str, autoprint: bool = False) -> Response:
    if fmt == "json":
        return audit_dict_or_model  # FastAPI serializes the model
    if fmt == "html":
        return HTMLResponse(render_html(audit_dict_or_model, autoprint=autoprint))
    if fmt == "pdf":
        data = render_pdf_bytes(audit_dict_or_model)
        return Response(
            content=data,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="{filename_stem}.pdf"',
            },
        )
    raise HTTPException(400, f"unsupported format: {fmt}")


@router.post("/render")
async def render_report(
    report: AuditReport,
    format: str = Query("json", pattern="^(json|html|pdf)$"),
):
    if format == "json":
        return report
    return _dispatch(report, format, filename_stem=report.case_id)


@router.get("/audit/{case_id}")
async def render_audit_by_id(
    case_id: str,
    format: str = Query("html", pattern="^(json|html|pdf)$"),
    autoprint: bool = Query(False, description="html 格式时注入自动打印脚本（前端「打印为PDF」用）"),
):
    """Export a previously-stored audit as a report (路演 C 举证 主入口)."""
    audit = await get_store().get_audit(case_id)
    if not audit:
        raise HTTPException(404, f"audit not found: {case_id}")
    return _dispatch(audit, format, filename_stem=case_id, autoprint=autoprint)


@router.post("/audit/{case_id}/archive")
async def archive_audit_pdf(case_id: str) -> dict:
    """Render the audit PDF and persist it to the object store (P9 §2.1⑥).

    Returns the object key + retrieval URL (GET /api/v1/files/{key})."""
    audit = await get_store().get_audit(case_id)
    if not audit:
        raise HTTPException(404, f"audit not found: {case_id}")
    pdf = render_pdf_bytes(audit)
    key = f"reports/{case_id}.pdf"
    storage_uri = get_object_store().put(key, pdf, content_type="application/pdf")
    return {
        "case_id": case_id,
        "key": key,
        "url": f"/api/v1/files/{key}",   # app-retrievable regardless of backend
        "storage_uri": storage_uri,      # backend-native (file path / s3://)
        "bytes": len(pdf),
    }
