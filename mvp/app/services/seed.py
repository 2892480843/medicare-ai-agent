"""Synthetic seed data — fills the store with fake but plausible audit reports
based on the golden CSV.

Use case: showing off the dashboard / cases page in a demo, without burning
LLM tokens to run real audits. All seeded records carry `metadata.seed=True`
and `batch_id="seed-demo"` so they're easy to spot/clean.
"""
from __future__ import annotations

import csv
import io
import random
from datetime import datetime, timedelta, timezone

from app.api.batch import GOLDEN_CSV, _parse_csv
from app.core.logger import logger
from app.models.audit import AuditReport, Violation
from app.models.evidence import Evidence
from app.services.storage.store import get_store

TYPE_LABEL: dict[str, tuple[str, str, str | None]] = {
    "off_label_use": ("超药品说明书适应症使用", "drug_label", "guide"),
    "overdose": ("超剂量使用", "drug_label", "guide"),
    "wrong_route": ("给药途径错误", "drug_label", None),
    "wrong_frequency": ("给药频次错误", "drug_label", None),
    "duration_too_long": ("疗程过长", "drug_label", "guide"),
    "interaction": ("联合用药禁忌", "drug_label", "paper_en"),
    "duplicate": ("同类药物重复使用", "drug_label", None),
    "contraindicated_population": ("特殊人群禁忌", "drug_label", "guide"),
    "not_first_line": ("未遵循一线治疗推荐", "guide", None),
    "lack_of_evidence": ("缺乏循证支持的滥用", "drug_label", None),
}

ACTION = {
    "high": "立即追回相关费用，约谈处方医师，记入医师档案",
    "medium": "追回相关费用，提示医师后续整改",
    "low": "记录留档，月度通报",
}


def _evidence_for(vtype: str, drug: str, dx: str) -> list[Evidence]:
    label, primary, secondary = TYPE_LABEL.get(
        vtype, ("违规", "drug_label", None)
    )
    items: list[Evidence] = [Evidence(
        source=primary,
        title=(f"{drug}说明书" if primary == "drug_label"
               else f"《{dx}临床诊疗指南》"),
        snippet=(
            f"[seed] 根据{primary}相关条目，本处方触发「{label}」。"
            f"完整原文请在配置真实 KnowS Key 后查看。"
        ),
        url=None,
        relevance=0.92,
    )]
    if secondary:
        items.append(Evidence(
            source=secondary,
            title=f"《{drug}相关循证证据》",
            snippet=(
                f"[seed] {drug} 在 {secondary} 中可检索到支持上述违规判定的"
                "权威文献条目。"
            ),
            url=None,
            relevance=0.85,
        ))
    return items


async def seed_from_golden(limit: int = 40) -> dict:
    """Generate synthetic AuditReports from the first N golden cases."""
    if not GOLDEN_CSV.exists():
        return {"seeded": 0, "error": f"golden CSV not found at {GOLDEN_CSV}"}

    raw = GOLDEN_CSV.read_text(encoding="utf-8")
    meta_by_id: dict[str, dict] = {
        row["case_id"]: row
        for row in csv.DictReader(io.StringIO(raw))
    }
    cases = _parse_csv(raw)[:limit]
    store = get_store()
    rng = random.Random(42)
    base_time = datetime.now(timezone.utc) - timedelta(days=14)

    # Create a seed batch entry
    batch_id = "seed-demo"
    if batch_id not in store.batches:
        await store.create_batch(total=len(cases), source="seed-demo")
        # We created with random uuid, overwrite to fixed id
        # Simpler: just construct directly:
        async with store._lock:
            # remove the random one we just created
            for bid in list(store.batches.keys()):
                if (store.batches[bid].get("source") == "seed-demo"
                        and bid != batch_id):
                    del store.batches[bid]
            store.batches[batch_id] = {
                "id": batch_id,
                "total": len(cases),
                "processed": 0,
                "failed": 0,
                "status": "running",
                "source": "seed-demo",
                "created_at": base_time.isoformat(),
                "completed_at": None,
            }

    seeded = 0
    async with store._lock:
        for rx in cases:
            meta = meta_by_id.get(rx.case_id, {})
            outcome = meta.get("expected_outcome", "compliant")
            dx = rx.diagnosis[0].text if rx.diagnosis else "未知"
            drug = rx.medications[0].name_cn if rx.medications else "未知"

            audited_at = base_time + timedelta(
                days=rng.randint(0, 14),
                hours=rng.randint(0, 23),
                minutes=rng.randint(0, 59),
            )

            violations: list[Violation] = []
            total_amount = 0.0
            if outcome == "violation":
                vtype = meta.get("expected_violation_type") or "off_label_use"
                severity = meta.get("expected_severity") or "medium"
                if severity == "none":
                    severity = "medium"
                amount = round(rng.uniform(50, 800), 2)
                total_amount = amount
                violations = [Violation(
                    type=vtype,
                    drug=drug,
                    description=(f"[seed] "
                                 f"{TYPE_LABEL.get(vtype, ('违规',))[0]} — "
                                 f"{drug}"),
                    severity=severity,
                    verdict=(
                        "violation" if rng.random() > 0.15
                        else "needs_review"
                    ),
                    reasoning_chain=[
                        f"诊断为 {dx}",
                        (f"处方 {drug} {rx.medications[0].dose} "
                         f"{rx.medications[0].frequency}"),
                        f"判定依据：{meta.get('notes', '违反相关规范')}",
                    ],
                    evidences=_evidence_for(vtype, drug, dx),
                    suggested_action=ACTION.get(severity, ACTION["medium"]),
                    estimated_amount_cny=amount,
                )]

            duration = rng.randint(4500, 16000)
            store.audits[rx.case_id] = {
                "case_id": rx.case_id,
                "audited_at": audited_at.isoformat(),
                "violations_count": len(violations),
                "total_amount_cny": total_amount,
                "duration_ms": duration,
                "batch_id": batch_id,
                "violations": [v.model_dump() for v in violations],
                "prescription": rx.model_dump(),
            }
            seeded += 1

        # finalize batch
        store.batches[batch_id]["processed"] = seeded
        store.batches[batch_id]["status"] = "done"
        store.batches[batch_id]["completed_at"] = (
            datetime.now(timezone.utc).isoformat()
        )
        await store._persist()

    logger.info(f"[seed] populated {seeded} synthetic audits")
    return {"seeded": seeded, "batch_id": batch_id}


async def seed_settlements() -> dict:
    """Generate and store synthetic settlement/claims data (F9-F13 basis).

    Derived from the golden 100 prescriptions with planted anomalies
    (swap / split / upcoding / low-bar / inflated / bed-renting) carrying
    ground-truth fraud_tag for evaluation.
    """
    from app.services.settlement.generator import (
        anomaly_summary, generate_settlements,
    )
    store = get_store()
    claims = generate_settlements()
    payload = [c.model_dump() for c in claims]
    await store.set_settlements(payload)
    summary = anomaly_summary(claims)
    logger.info(f"[seed] settled {summary['total_claims']} claims; anomalies={summary['planted']}")
    return {"seeded": summary}


async def clear_all() -> dict:
    """Wipe all stored audits, feedback, batches, regulation data."""
    store = get_store()
    audits_n = len(store.audits)
    fb_n = len(store.feedback)
    bt_n = len(store.batches)
    st_n = len(store.settlements)
    async with store._lock:
        store.audits.clear()
        store.feedback.clear()
        store.batches.clear()
        store.settlements.clear()
        store.leads.clear()
        store.risk_flags.clear()
        store.promoted_rules.clear()
        await store._persist()
    logger.info(
        f"[seed] cleared {audits_n} audits / {fb_n} fb / {bt_n} batches / {st_n} settlements"
    )
    return {
        "cleared": True,
        "audits_removed": audits_n,
        "feedback_removed": fb_n,
        "batches_removed": bt_n,
        "settlements_removed": st_n,
    }
