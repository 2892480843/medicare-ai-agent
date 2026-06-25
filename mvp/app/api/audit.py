from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from app.core.exceptions import LLMError
from app.core.logger import logger
from app.models.audit import AuditReport
from app.models.prescription import Prescription
from app.services.agent.factory import make_auditor
from app.services.knows.client import KnowsClient
from app.services.parser.prescription import parse_text
from app.services.storage.store import get_store

router = APIRouter(tags=["audit"])


def get_knows(request: Request) -> KnowsClient:
    return request.app.state.knows


class TextAuditRequest(BaseModel):
    text: str
    case_id: str | None = None


def _fallback_rx(text: str, case_id: str | None) -> Prescription:
    """Best-effort structured parse when the LLM parser is unavailable.

    Extracts age/gender/labs/diagnosis/medications with line-oriented regex so
    the rule engine still gets a usable Prescription without an LLM key. Less
    accurate than the LLM parser — only used to keep the pipeline alive.
    """
    import re
    import uuid

    from app.models.prescription import (
        Diagnosis, Medication, Patient, PatientLabs,
    )

    age_m = re.search(r"(\d{1,3})\s*岁", text)
    gender = "F" if ("女" in text or "F" in text) else "M"
    age = int(age_m.group(1)) if age_m else 0
    egfr_m = re.search(r"eGFR\s*[:是为]?\s*(\d+(?:\.\d+)?)", text)
    cr_m = re.search(r"肌酐\s*[:是为]?\s*(\d+(?:\.\d+)?)", text)
    special: list[str] = []
    if age >= 65:
        special.append("老年")
    if egfr_m and float(egfr_m.group(1)) < 60:
        special.append("肾功能不全")
    for kw, tag in [("孕中期", "孕中期"), ("孕晚期", "孕晚期"),
                    ("孕早期", "孕早期"), ("妊娠", "妊娠"), ("孕妇", "妊娠"),
                    ("儿童", "儿童"), ("肝功能不全", "肝功能不全"),
                    ("肾功能不全", "肾功能不全")]:
        if kw in text:
            special.append(tag)
    special = list(dict.fromkeys(special))  # dedup, keep order

    # Diagnosis: prefer the line starting with 诊断
    dx_text = ""
    dx_line = re.search(r"诊断\s*[:：]?\s*(.+)", text)
    if dx_line:
        dx_text = dx_line.group(1).strip().splitlines()[0]
    icd_m = re.search(r"([A-Z]\d{2}(?:\.\d+)?)", dx_text or text)
    icd = icd_m.group(1) if icd_m else "R69"

    # Medications: split the 处方 section into numbered items, then parse each.
    # Items may span lines (e.g. "3) 辛伐他汀 ...\n   红霉素 ...").
    _FORMS = r"(?:片|胶囊|注射液|注射剂|肠溶片|肠溶胶囊|缓释片|缓释胶囊|颗粒|口服液|乳膏|滴眼液|吸入剂|气雾剂)"
    # Bare drug names that often appear without a 剂型 suffix.
    _BARE = r"(?:辛伐他汀|阿托伐他汀|洛伐他汀|瑞舒伐他汀|普伐他汀|华法林|地高辛|氨氯地平|硝苯地平|美托洛尔|阿司匹林|氯吡格雷)"
    meds: list[Medication] = []

    rx_section = text.split("处方", 1)[-1] if "处方" in text else text
    # Split on line-leading item markers "1)" "2." "(3)" only (NOT dose digits).
    item_chunks = re.split(r"\n\s*\d+[\)\.、]\s*|\n\s*\(\d+\)\s*", rx_section)
    for chunk in item_chunks:
        chunk = chunk.strip()
        if not chunk:
            continue
        # A chunk may contain a primary drug + a co-administered drug (he + 红霉素).
        # Find ALL drug names in the chunk; the first is primary, rest become their
        # own Medication entries so interaction rules can see them.
        names = re.findall(rf"([\u4e00-\u9fa5A-Za-z]+(?:{_FORMS}|))", chunk)
        # Keep only ones that look like real drugs: end with a 剂型 OR match bare list.
        drug_names: list[str] = []
        for n in names:
            n = n.strip()
            if len(n) < 2:
                continue
            is_form = re.search(rf"{_FORMS}$", n)
            is_bare = re.fullmatch(_BARE, n)
            if is_form or is_bare:
                if n not in drug_names:
                    drug_names.append(n)
        if not drug_names:
            continue

        # Per-chunk shared frequency / route / duration (may be stated once).
        freq = None
        freq_m = re.search(r"\b(qd|bid|tid|qid|qn|qod|prn|qw|q\d+h)\b", chunk, re.I)
        if freq_m:
            freq = freq_m.group(1).lower()
        else:
            times_m = re.search(r"每日(\d)次|每天(\d)次|日(\d)次|每晚", chunk)
            if times_m:
                if "每晚" in chunk:
                    freq = "qn"
                else:
                    n = next((g for g in times_m.groups() if g), None)
                    freq = {"1": "qd", "2": "bid", "3": "tid", "4": "qid"}.get(n or "", "qd")
        route = "iv" if ("静脉" in chunk or "静滴" in chunk) else "po"
        dur_m = re.search(r"(\d+)\s*(?:天|日)", chunk)
        dur = int(dur_m.group(1)) if dur_m else 0

        # Per-drug dose: prefer "每次X" (single dose) over the first number (spec).
        for dn in drug_names:
            existing = [m.name_cn for m in meds]
            if dn in existing:
                continue
            each_m = re.search(r"每次\s*(\d+(?:\.\d+)?\s*(?:mg|g|万U|万u|μg|ug|U))", chunk, re.I)
            if each_m:
                dose = each_m.group(1).replace(" ", "")
            else:
                dose_m = re.search(r"(\d+(?:\.\d+)?\s*(?:mg|g|万U|万u|μg|ug|U))", chunk, re.I)
                dose = dose_m.group(1).replace(" ", "") if dose_m else ""
            try:
                meds.append(Medication(
                    name_cn=dn, dose=dose,
                    frequency=freq or "qd", route=route, duration_days=dur,
                ))
            except Exception:
                continue

    return Prescription(
        case_id=case_id or f"AUTO-{uuid.uuid4().hex[:8].upper()}",
        patient=Patient(
            age=age or 0, gender=gender, special=special,
            labs=PatientLabs(
                eGFR=float(egfr_m.group(1)) if egfr_m else None,
                creatinine_umol_l=float(cr_m.group(1)) if cr_m else None,
            ),
        ),
        diagnosis=[Diagnosis(icd10=icd, text=dx_text or text[:60])],
        medications=meds,
        source="manual",
    )


@router.post("/audit/from-text", response_model=AuditReport)
async def audit_from_text(
    req: TextAuditRequest,
    knows: KnowsClient = Depends(get_knows),
) -> AuditReport:
    rx: Prescription
    try:
        rx = await parse_text(req.text, case_id=req.case_id)
    except LLMError as e:
        logger.warning(f"parser LLM unavailable ({e}); using fallback parse")
        rx = _fallback_rx(req.text, req.case_id)
    except Exception as e:
        raise HTTPException(400, f"处方解析失败: {e}")
    auditor = make_auditor(knows)
    report = await auditor.audit(rx)
    await get_store().save_audit(report)
    return report


@router.post("/audit/from-structured", response_model=AuditReport)
async def audit_from_structured(
    rx: Prescription,
    knows: KnowsClient = Depends(get_knows),
) -> AuditReport:
    auditor = make_auditor(knows)
    report = await auditor.audit(rx)
    await get_store().save_audit(report)
    return report
