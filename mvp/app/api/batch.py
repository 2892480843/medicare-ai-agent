"""Batch audit endpoints — upload CSV or run the built-in golden set."""
from __future__ import annotations

import asyncio
import csv
import io
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from pydantic import BaseModel

from app.config import settings
from app.core.auth import User, get_current_user
from app.core.logger import logger
from app.models.prescription import (
    Diagnosis, Medication, Patient, PatientLabs, Prescription,
)
from app.services.cqrs.commands import CommandService
from app.services.events.events import BatchCompleted
from app.services.storage.store import get_store

router = APIRouter(prefix="/batch", tags=["batch"])

GOLDEN_CSV = (
    Path(__file__).resolve().parents[3] / "测试数据" / "黄金集_100张处方.csv"
)


def _safe_float(x: str) -> float | None:
    x = (x or "").strip()
    if not x:
        return None
    try:
        return float(x)
    except ValueError:
        return None


def _parse_co_meds(s: str) -> list[Medication]:
    if not s or s.strip().lower() == "none":
        return []
    out: list[Medication] = []
    for chunk in s.split(";"):
        parts = [p.strip() for p in chunk.strip().split("|")]
        if len(parts) < 5:
            continue
        try:
            out.append(Medication(
                name_cn=parts[0], dose=parts[1],
                frequency=parts[2], route=parts[3],
                duration_days=int(parts[4]),
            ))
        except Exception:
            continue
    return out


def _row_to_prescription(row: dict) -> Prescription:
    special = (
        []
        if row["patient_special"].strip().lower() == "none"
        else [s.strip() for s in row["patient_special"].split(";") if s.strip()]
    )
    patient = Patient(
        age=int(row["patient_age"]),
        gender=row["patient_gender"],
        special=special,
        labs=PatientLabs(
            creatinine_umol_l=_safe_float(row.get("patient_cr_umol_l", "")),
            eGFR=_safe_float(row.get("patient_egfr", "")),
            alt=_safe_float(row.get("patient_alt", "")),
        ),
    )
    primary = Medication(
        name_cn=row["drug_name"], dose=row["drug_dose"],
        frequency=row["drug_freq"], route=row["drug_route"],
        duration_days=int(row["drug_duration_days"]),
    )
    meds = [primary] + _parse_co_meds(row.get("co_medications", ""))
    return Prescription(
        case_id=row["case_id"],
        patient=patient,
        diagnosis=[Diagnosis(icd10=row["diagnosis_icd10"], text=row["diagnosis_text"])],
        medications=meds,
        source="batch",
    )


def _parse_csv(text: str) -> list[Prescription]:
    out: list[Prescription] = []
    for row in csv.DictReader(io.StringIO(text)):
        try:
            out.append(_row_to_prescription(row))
        except Exception:
            continue
    return out


class GoldenRequest(BaseModel):
    limit: int = 10
    concurrency: int = 4


async def _run_batch(
    batch_id: str, cases: list[Prescription], cmd: CommandService, concurrency: int,
):
    store = get_store()
    await store.update_batch(batch_id, status="running")
    sem = asyncio.Semaphore(concurrency)

    async def one(rx: Prescription):
        async with sem:
            try:
                # CommandService: 分级路由 + 落库 + 逐案发布 PrescriptionAudited
                await cmd.audit(rx, batch_id=batch_id)
                await store.increment_batch(batch_id, failed=False)
            except Exception as e:
                logger.error(f"[batch:{batch_id}] {rx.case_id} failed: {e}")
                await store.increment_batch(batch_id, failed=True)

    await asyncio.gather(*[one(c) for c in cases])

    if cmd.bus:
        b = await store.get_batch(batch_id)
        if b:
            await cmd.bus.publish(BatchCompleted(
                batch_id=batch_id, total=b.get("total", 0), failed=b.get("failed", 0),
            ))


async def _enqueue(
    request: Request,
    cases: list[Prescription],
    source: str,
    concurrency: int,
    actor: str | None = None,
) -> dict:
    store = get_store()
    batch_id = await store.create_batch(total=len(cases), source=source)

    # P1: offload to Celery workers (shared PG + Redis), else in-process asyncio.
    if (settings.batch_backend or "inprocess").lower() == "celery":
        from app.worker.tasks import audit_case_task

        for rx in cases:
            audit_case_task.delay(rx.model_dump(), batch_id)
        return {"batch_id": batch_id, "total": len(cases),
                "status": "queued", "backend": "celery"}

    cmd = CommandService(
        knows=getattr(request.app.state, "knows", None),
        bus=getattr(request.app.state, "event_bus", None),
        actor=actor,
    )
    asyncio.create_task(_run_batch(batch_id, cases, cmd, concurrency))
    return {"batch_id": batch_id, "total": len(cases),
            "status": "queued", "backend": "inprocess"}


@router.post("/run-golden")
async def run_golden(
    req: GoldenRequest, request: Request,
    user: User = Depends(get_current_user),
):
    if not GOLDEN_CSV.exists():
        raise HTTPException(404, f"golden CSV not found: {GOLDEN_CSV}")
    cases = _parse_csv(GOLDEN_CSV.read_text(encoding="utf-8"))[: req.limit]
    if not cases:
        raise HTTPException(500, "empty golden set")
    return await _enqueue(request, cases, "golden", req.concurrency, actor=user.username)


@router.post("/upload")
async def upload_csv(
    request: Request,
    file: UploadFile = File(...),
    concurrency: int = 4,
    user: User = Depends(get_current_user),
):
    if not file.filename or not file.filename.endswith(".csv"):
        raise HTTPException(415, "expecting .csv file")
    raw = await file.read()
    if len(raw) > 5 * 1024 * 1024:
        raise HTTPException(413, "csv exceeds 5MB")
    try:
        cases = _parse_csv(raw.decode("utf-8"))
    except UnicodeDecodeError:
        raise HTTPException(400, "csv encoding must be utf-8")
    if not cases:
        raise HTTPException(400, "no parseable rows in csv")
    return await _enqueue(
        request, cases, f"upload:{file.filename}", concurrency, actor=user.username
    )


@router.get("/{batch_id}")
async def get_batch_status(batch_id: str):
    batch = await get_store().get_batch(batch_id)
    if not batch:
        raise HTTPException(404, "batch not found")
    return batch


@router.get("")
async def list_batches(limit: int = 20):
    return await get_store().list_batches(limit=limit)


@router.get("/{batch_id}/export")
async def export_batch(batch_id: str, format: str = "csv"):
    """Export batch results.

    format:
      - csv  : one-row-per-case summary (default)
      - pdf  : a ZIP of one PDF report per case (machine-readable summaries)
      - html : a ZIP of one self-contained HTML report per case (full CN, print)
      - zip  : alias of pdf
    """
    from fastapi.responses import Response
    from fastapi.responses import StreamingResponse

    from app.services.report.html_render import render_html
    from app.services.report.pdf_render import render_pdf_bytes

    store = get_store()
    batch = await store.get_batch(batch_id)
    if not batch:
        raise HTTPException(404, "batch not found")
    if format not in {"csv", "pdf", "html", "zip"}:
        raise HTTPException(400, f"unsupported format: {format}")

    audits = await store.list_audits(batch_id=batch_id, limit=10000)

    # ---- CSV summary (also embedded inside the ZIPs) ----
    def _build_csv() -> str:
        buf = io.StringIO()
        buf.write("﻿")  # BOM for Excel CJK
        writer = csv.writer(buf)
        writer.writerow([
            "case_id", "审核时间", "违规数", "违规类型",
            "严重度", "估算金额", "耗时(ms)", "建议处置",
        ])
        sev_rank = {"high": 3, "medium": 2, "low": 1, "none": 0}
        for a in audits:
            violations = a.get("violations", [])
            types = "；".join(sorted(set(v.get("type", "") for v in violations)))
            sev = max(
                [v.get("severity", "none") for v in violations],
                default="none", key=lambda s: sev_rank.get(s, 0),
            )
            actions = "；".join(sorted(set(
                v.get("suggested_action", "") for v in violations
            )))[:120]
            writer.writerow([
                a.get("case_id", ""),
                a.get("audited_at", "")[:19].replace("T", " "),
                a.get("violations_count", 0),
                types,
                sev,
                f"{a.get('total_amount_cny', 0):.2f}",
                a.get("duration_ms", 0),
                actions,
            ])
        return buf.getvalue()

    if format == "csv":
        return Response(
            content=_build_csv(),
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": f"attachment; filename=batch_{batch_id}.csv",
            },
        )

    # ---- PDF / HTML ZIP bundle ----
    import zipfile

    zip_buf = io.BytesIO()
    safe_batch = "".join(c if c.isalnum() else "_" for c in batch_id)[:32]
    with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
        # 1) summary CSV always included
        zf.writestr(f"batch_{safe_batch}_summary.csv", _build_csv())
        # 2) one report per case
        ext = "pdf" if format in {"pdf", "zip"} else "html"
        for a in audits:
            cid = a.get("case_id", "unknown")
            safe_cid = "".join(c if c.isalnum() else "_" for c in cid)[:48] or "case"
            if ext == "pdf":
                content = render_pdf_bytes(a)
            else:
                content = render_html(a).encode("utf-8")
            zf.writestr(f"reports/{safe_cid}.{ext}", content)

    zip_buf.seek(0)
    return StreamingResponse(
        zip_buf,
        media_type="application/zip",
        headers={
            "Content-Disposition": (
                f'attachment; filename="batch_{safe_batch}_reports_{ext}.zip"'
            ),
        },
    )
