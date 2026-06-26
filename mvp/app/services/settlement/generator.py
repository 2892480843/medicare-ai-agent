"""Settlement data generator — derives insurance-claim records from the
golden prescription set, with deliberately planted anomalies.

Why synthetic: the real claims data (机构/医生/费用/DRG) is not available in
this env, so we derive it from the 100 golden prescriptions and *plant*
detectable fraud/upcoding/split-hospitalization cases (~20%) with ground-truth
tags. Every planted case is designed to be caught by the corresponding
detection module, so demos and eval have a known hit set.
"""
from __future__ import annotations

import csv
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.core.logger import logger
from app.models.settlement import Settlement

GOLDEN_CSV = (
    Path(__file__).resolve().parents[4] / "测试数据" / "黄金集_100张处方.csv"
)

# 8 fictional provider orgs with a baseline "honesty" weight.
ORGS = [
    ("ORG-01", "市第一人民医院"),
    ("ORG-02", "市第二人民医院"),
    ("ORG-03", "区中心医院"),
    ("ORG-04", "县人民医院"),
    ("ORG-05", "社区卫生服务中心"),
    ("ORG-06", "康民私立医院"),     # will be the "problem" org
    ("ORG-07", "中西医结合医院"),
    ("ORG-08", "乡镇卫生院"),
]
# Problem org pumps high-cost nutritional/auxiliary injectables.
_PROBLEM_ORG = "ORG-06"

DOCTORS_PER_ORG = 3
_DIP_POINT_PRICE = 8.0   # DIP 分值单价 (元/点)，区域统筹下的结算系数
DEPARTMENTS = ["内科", "呼吸科", "内分泌科", "心内科", "外科", "急诊", "肿瘤科"]

# High-cost auxiliary drugs prone to swap/overuse (swap targets).
_HIGH_VALUE_AUX = ["单唾液酸四己糖神经节苷脂钠", "注射用血栓通", "脑蛋白水解物注射液",
                   "鹿瓜多肽注射液", "喜炎平注射液"]

# outpatient-capable minor diagnoses that should NOT be inpatient (low-bar).
_OUTPATIENT_DX = ["J06.9", "J11.1", "A09"]  # URI, flu, infective diarrhea

# A small DRG table: code -> (base_weight, typical_los, typical_cost).
DRG_TABLE = {
    "AH1": (1.8, 8, 9500),    # 心衰
    "ES1": (1.2, 7, 7200),    # 糖尿病
    "JJ1": (1.5, 9, 8800),    # 肺炎
    "QU1": (0.8, 3, 3200),    # 简单感染（低权重，高编目标）
    "R1":  (0.6, 2, 2400),    # 极轻症
}


def _pick_drg(icd10: str, rng: random.Random) -> tuple[str, float, int, float]:
    if icd10.startswith(("I1", "I5")):
        base = "AH1"
    elif icd10.startswith("E1"):
        base = "ES1"
    elif icd10.startswith(("J1", "J0")):
        base = "JJ1"
    else:
        base = rng.choice(["QU1", "R1"])
    w, los, cost = DRG_TABLE[base]
    return base, float(w), los, float(cost)


def _safe_float(x: str) -> float | None:
    x = (x or "").strip()
    try:
        return float(x) if x else None
    except ValueError:
        return None


def generate_settlements(seed: int = 2026) -> list[Settlement]:
    """Generate ~N settlement records from the golden CSV with planted anomalies.

    Each golden case may fan out into 1-3 claims (to enable split-hospitalization
    and frequency signals). Planted anomalies carry a fraud_tag != "none".
    """
    if not GOLDEN_CSV.exists():
        logger.warning(f"[settlement] golden CSV not found: {GOLDEN_CSV}")
        return []

    rng = random.Random(seed)
    with GOLDEN_CSV.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    out: list[Settlement] = []
    claim_seq = 0
    base_day = datetime.now(timezone.utc) - timedelta(days=90)

    # Pre-assign a "problem doctor" per org for planted anomalies.
    problem_doctor = {
        org_id: f"DR-{org_id}-2" for org_id, _ in ORGS
    }

    for row in rows:
        icd = row["diagnosis_icd10"]
        dx = row["diagnosis_text"]
        drug = row["drug_name"]

        # 1-3 claims per golden case
        n_claims = rng.choices([1, 2, 3], weights=[0.7, 0.2, 0.1])[0]
        is_inpatient = rng.random() < 0.35

        # Decide if THIS golden case becomes a planted anomaly source.
        # ~20% of cases; anomaly type chosen deterministically.
        planted: str = "none"
        roll = rng.random()
        if roll < 0.05:
            planted = "swap_high_value_drug"
        elif roll < 0.09:
            planted = "split_hospitalization"
        elif roll < 0.13:
            planted = "drg_upcoding"
        elif roll < 0.16:
            planted = "low_bar_admission"
        elif roll < 0.185:
            planted = "inflated_frequency"
        elif roll < 0.20:
            planted = "bed_renting"

        for k in range(n_claims):
            claim_seq += 1
            # Org assignment: anomalies skew to the problem org.
            if planted != "none" and rng.random() < 0.6:
                org_id, org_name = _PROBLEM_ORG, "康民私立医院"
            else:
                org_id, org_name = rng.choice(ORGS)
            department = rng.choice(DEPARTMENTS)
            doctor_id = problem_doctor[org_id] if (
                planted != "none" and rng.random() < 0.5
            ) else f"DR-{org_id}-{rng.randint(1, DOCTORS_PER_ORG)}"
            doctor_name = f"{doctor_id}号医师"

            visit_date = (base_day + timedelta(days=rng.randint(0, 89))).strftime("%Y-%m-%d")

            # Base drug cost from duration, randomized.
            dur = int(row.get("drug_duration_days") or 7)
            unit_cost = rng.uniform(8, 60)
            drug_cost = round(unit_cost * dur * rng.uniform(0.8, 1.2), 2)

            actual_drug = drug
            actual_dx = dx
            actual_icd = icd
            visit_type = "inpatient" if is_inpatient else "outpatient"
            drg_code = None
            drg_weight = None
            los = None
            readmit = False
            total_cost = drug_cost
            tag = "none"

            # ---- plant anomalies ----
            if planted == "swap_high_value_drug":
                actual_drug = rng.choice(_HIGH_VALUE_AUX)
                drug_cost = round(rng.uniform(300, 900), 2)  # expensive
                total_cost = drug_cost
                tag = "swap_high_value_drug"
            elif planted == "inflated_frequency":
                # bill multiple units → drug cost inflated 3-5x
                drug_cost = round(drug_cost * rng.uniform(3, 5), 2)
                total_cost = drug_cost
                tag = "inflated_frequency"
            elif planted == "split_hospitalization" and is_inpatient:
                # this case will produce a near-term readmit (handled below)
                visit_type = "inpatient"
                tag = "split_hospitalization"
            elif planted == "low_bar_admission":
                if actual_icd in _OUTPATIENT_DX:
                    visit_type = "inpatient"  # should have been outpatient
                    tag = "low_bar_admission"
            elif planted == "bed_renting" and is_inpatient:
                # long LOS but almost no diagnostics cost
                tag = "bed_renting"
            elif planted == "drg_upcoding" and is_inpatient:
                # inflate ICD to a heavier DRG
                actual_icd = "I50.9"  # heart failure → AH1 heavy
                actual_dx = "充血性心力衰竭"
                tag = "drg_upcoding"

            if visit_type == "inpatient":
                drg_code, drg_weight, los, base_cost = _pick_drg(actual_icd, rng)
                total_cost = round(base_cost * rng.uniform(0.85, 1.15), 2)
                # bed-renting: long LOS, tiny daily diagnostic spend
                if tag == "bed_renting":
                    los = rng.randint(20, 35)
                    total_cost = round(los * rng.uniform(120, 180), 2)
                # upcoding already routed to heavy DRG via actual_icd
            else:
                total_cost = round(drug_cost + rng.uniform(20, 150), 2)

            # DIP 病种分值（住院）：基准随病种(权重)，问题院/高编案例套高分值
            dip_score = None
            dip_payment = None
            if visit_type == "inpatient" and drg_weight:
                base_points = drg_weight * 1000.0
                if org_id == _PROBLEM_ORG or tag in ("drg_upcoding", "low_bar_admission"):
                    inflate = rng.uniform(1.3, 1.6)   # 分值相对成本虚高
                else:
                    inflate = rng.uniform(0.92, 1.12)
                dip_score = round(base_points * inflate, 1)
                dip_payment = round(dip_score * _DIP_POINT_PRICE, 2)

            insurance_paid = round(total_cost * rng.uniform(0.55, 0.85), 2)

            out.append(Settlement(
                claim_id=f"CLM-{claim_seq:05d}",
                case_id=row["case_id"],
                org_id=org_id, org_name=org_name,
                department=department,
                doctor_id=doctor_id, doctor_name=doctor_name,
                visit_type=visit_type,
                visit_date=visit_date,
                diagnosis_icd10=actual_icd,
                diagnosis_text=actual_dx,
                drug_name=actual_drug,
                drug_total_cost_cny=round(drug_cost, 2),
                total_cost_cny=total_cost,
                insurance_paid_cny=insurance_paid,
                drg_code=drg_code,
                drg_weight=drg_weight,
                dip_score=dip_score,
                dip_payment_cny=dip_payment,
                los_days=los,
                readmit_within_15d=False,
                fraud_tag=tag,
            ))

    # Post-pass: mark split-hospitalization — for each org+patient-ish key,
    # if two inpatient claims of the planted type fall within 15 days, flag the 2nd.
    _mark_split_readmissions(out, rng)
    _plant_referral_ring(out)

    logger.info(
        f"[settlement] generated {len(out)} claims; "
        f"planted anomalies: {sum(1 for s in out if s.fraud_tag != 'none')}"
    )
    return out


def _plant_referral_ring(claims: list[Settlement]) -> None:
    """转诊/回流环：让少数医生执业于多家机构（共享医生边），形成可追踪的多跳转诊链。
    现实意义——医生跨机构执业 / 患者被引流，是转诊回流网络的核心识别信号。"""
    ring = [
        ("DR-RING-甲", ["ORG-01", "ORG-02"]),
        ("DR-RING-乙", ["ORG-02", "ORG-03"]),
        ("DR-RING-丙", ["ORG-03", "ORG-04"]),
        ("DR-RING-丁", ["ORG-06", "ORG-02"]),
    ]
    by_org: dict[str, list[Settlement]] = {}
    for s in claims:
        by_org.setdefault(s.org_id, []).append(s)
    cursor: dict[str, int] = {}
    for doc, orgs in ring:
        for org in orgs:
            group = by_org.get(org, [])
            i = cursor.get(org, 0)
            assigned = 0
            while i < len(group) and assigned < 2:
                group[i].doctor_id = doc
                group[i].doctor_name = f"{doc}医师"
                i += 1
                assigned += 1
            cursor[org] = i


def _mark_split_readmissions(claims: list[Settlement], rng: random.Random):
    """For split-hospitalization planted claims, create a sibling readmit
    within 15 days so the detector can find them."""
    by_case: dict[str, list[Settlement]] = {}
    for c in claims:
        by_case.setdefault(c.case_id, []).append(c)

    seq = 100000
    for case_id, group in by_case.items():
        splits = [c for c in group if c.fraud_tag == "split_hospitalization"]
        for s in splits:
            # add a near-term readmit sibling
            seq += 1
            d0 = datetime.strptime(s.visit_date, "%Y-%m-%d")
            d1 = d0 + timedelta(days=rng.randint(5, 14))
            s.readmit_within_15d = True
            claims.append(Settlement(
                claim_id=f"CLM-R{seq:05d}",
                case_id=case_id,
                org_id=s.org_id, org_name=s.org_name,
                department=s.department,
                doctor_id=s.doctor_id, doctor_name=s.doctor_name,
                visit_type="inpatient",
                visit_date=d1.strftime("%Y-%m-%d"),
                diagnosis_icd10=s.diagnosis_icd10,
                diagnosis_text=s.diagnosis_text,
                drug_name=s.drug_name,
                drug_total_cost_cny=round(s.drug_total_cost_cny * 0.6, 2),
                total_cost_cny=round(s.total_cost_cny * 0.7, 2),
                insurance_paid_cny=round(s.insurance_paid_cny * 0.7, 2),
                drg_code=s.drg_code, drg_weight=s.drg_weight,
                los_days=max(3, (s.los_days or 6) - 3),
                readmit_within_15d=True,
                fraud_tag="split_hospitalization",
            ))


def anomaly_summary(claims: list[Settlement]) -> dict:
    """Count planted anomalies by tag — used for eval (recall denominator)."""
    counts: dict[str, int] = {}
    for c in claims:
        if c.fraud_tag != "none":
            counts[c.fraud_tag] = counts.get(c.fraud_tag, 0) + 1
    return {"total_claims": len(claims), "planted": counts}
