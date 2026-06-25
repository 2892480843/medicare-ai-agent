"""F11 — DRG/DIP compliance auditing (赛道方向④).

Detects DRG-payment-gaming patterns using only claim-level data + a small DRG
weight table. Each finding is an explainable Lead.

Patterns:
  - drg_upcoding        : a DRG whose CMI/weight at an org is an outlier vs peers,
                          or an ICD that was reassigned to a heavier DRG
  - low_bar_admission   : trivial/mild diagnosis admitted as inpatient
  - split_hospitalization (shared with F10, DRG-specific view): readmits
                          repeatedly at DRG-boundary LOS
  - service_skimming    : a low weight/CMI case-mix suggesting avoidance of
                          severe cases (the inverse of upcoding at fund level)
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime

from app.models.settlement import Lead, LeadEvidence
from app.services.regulation.stats_utils import (
    mean, percentile, risk_from_z, severity_from_score, zscore,
)

# Diagnoses that are typically outpatient-managed → low-bar admission if inpatient.
_OUTPATIENT_DX_PREFIXES = ["J06", "J11", "A09", "R69"]
# Lightweight DRGs (low weight) — being reassigned away from these to heavier
# ones is the upcoding signal.
_LIGHT_DRG = {"QU1", "R1"}


def _now() -> str:
    return datetime.utcnow().isoformat()


def audit_drg(claims: list[dict]) -> list[Lead]:
    leads: list[Lead] = []
    leads.extend(_drg_upcoding(claims))
    leads.extend(_low_bar_admission(claims))
    leads.extend(_split_at_boundary(claims))
    leads.extend(_service_skimming(claims))

    seen: dict[tuple, Lead] = {}
    for l in leads:
        key = (l.lead_type, l.org_id or "", l.drug or "")
        prev = seen.get(key)
        if prev is None or l.risk_score > prev.risk_score:
            seen[key] = l
    return sorted(seen.values(), key=lambda l: l.risk_score, reverse=True)


def _org_inpatients(claims: list[dict]) -> dict[str, list[dict]]:
    by_org: dict[str, list[dict]] = defaultdict(list)
    for c in claims:
        if c.get("visit_type") == "inpatient":
            by_org[c.get("org_id", "?")].append(c)
    return by_org


def _drg_upcoding(claims: list[dict]) -> list[Lead]:
    """An org whose average DRG weight (CMI) is a high outlier → upcoding."""
    by_org = _org_inpatients(claims)
    if len(by_org) < 3:
        return []
    # org CMI
    org_cmi: dict[str, float] = {}
    for org, items in by_org.items():
        weights = [i.get("drg_weight") or 0 for i in items if i.get("drg_weight")]
        org_cmi[org] = mean(weights) if weights else 0.0
    cmi_values = list(org_cmi.values())
    med = percentile(cmi_values, 50)

    leads: list[Lead] = []
    for org, cmi in org_cmi.items():
        if cmi <= med or cmi <= 0:
            continue
        z = zscore(cmi, cmi_values)
        if z < 1.2:
            continue
        items = by_org[org]
        # also count reassigned-from-light cases (icd light but drg heavy)
        score = risk_from_z(z, scale=30)
        org_name = items[0].get("org_name", org)
        leads.append(Lead(
            id=f"LEAD-DRG-UP-{org}",
            module="drg_auditor",
            lead_type="drg_upcoding",
            org_id=org, org_name=org_name,
            risk_score=score,
            severity=severity_from_score(score),
            description=(
                f"「{org_name}」住院病例平均 DRG 权重（CMI）{cmi:.2f}，"
                f"显著高于同级中位 {med:.2f}（z={z:+.1f}），疑存在高编/upcoding。"
            ),
            evidence=[LeadEvidence(
                kind="stat", metrics={
                    "org_cmi": round(cmi, 3),
                    "peer_median_cmi": round(med, 3),
                    "z_score": round(z, 2),
                    "case_count": len(items),
                },
                description="机构 DRG 平均权重(CMI) vs 同级中位（z-score）",
            )],
            related_claims=[i["claim_id"] for i in items][:30],
            suggested_action="抽查主要诊断/手术编码，核对病案实质是否匹配高权重 DRG",
            detected_at=_now(),
        ))
    return leads


def _low_bar_admission(claims: list[dict]) -> list[Lead]:
    """Trivial diagnoses admitted as inpatient."""
    leads: list[Lead] = []
    flagged: dict[str, list[dict]] = defaultdict(list)
    for c in claims:
        if c.get("visit_type") != "inpatient":
            continue
        icd = c.get("diagnosis_icd10") or ""
        if any(icd.startswith(p) for p in _OUTPATIENT_DX_PREFIXES):
            flagged[c.get("org_id", "?")].append(c)

    for org, items in flagged.items():
        if len(items) < 1:
            continue
        total = sum(i.get("insurance_paid_cny", 0) for i in items)
        score = round(min(100.0, 45 + len(items) * 14), 1)
        org_name = items[0].get("org_name", org)
        leads.append(Lead(
            id=f"LEAD-DRG-LOW-{org}",
            module="drg_auditor",
            lead_type="low_bar_admission",
            org_id=org, org_name=org_name,
            risk_score=score,
            severity=severity_from_score(score),
            description=(
                f"「{org_name}」{len(items)} 笔轻症（上感/流感/腹泻）按住院结算，"
                f"涉及医保支付 ¥{total:,.0f}，疑为低标入院套取 DRG 费用。"
            ),
            evidence=[LeadEvidence(
                kind="rule", metrics={
                    "case_count": len(items),
                    "total_paid": round(total, 2),
                    "mild_dx_prefixes": _OUTPATIENT_DX_PREFIXES,
                },
                description="轻症诊断 × 住院结算（低标入院规则）",
            )],
            related_claims=[i["claim_id"] for i in items][:30],
            suggested_action="核对入院指征，判定是否本可门诊处置却按住院结算",
            detected_at=_now(),
        ))
    return leads


def _split_at_boundary(claims: list[dict]) -> list[Lead]:
    """DRG-specific view: repeated readmissions clustered at low-LOS boundary."""
    by_org = _org_inpatients(claims)
    leads: list[Lead] = []
    for org, items in by_org.items():
        readmits = [i for i in items if i.get("readmit_within_15d")]
        if len(readmits) < 2:
            continue
        # are LOSs suspiciously at DRG-reset boundary (short)?
        short = [i for i in readmits if (i.get("los_days") or 0) <= 5]
        if len(short) < 1:
            continue
        total = sum(i.get("insurance_paid_cny", 0) for i in readmits)
        score = round(min(100.0, 50 + len(readmits) * 10), 1)
        org_name = items[0].get("org_name", org)
        leads.append(Lead(
            id=f"LEAD-DRG-SPLIT-{org}",
            module="drg_auditor",
            lead_type="split_hospitalization",
            org_id=org, org_name=org_name,
            risk_score=score,
            severity=severity_from_score(score),
            description=(
                f"「{org_name}」{len(readmits)} 笔 DRG 临界短住院 + 15日内再入院，"
                f"涉及 ¥{total:,.0f}，疑为分解住院重复结算 DRG 费用。"
            ),
            evidence=[LeadEvidence(
                kind="rule", metrics={
                    "readmit_count": len(readmits),
                    "short_los_count": len(short),
                    "total_paid": round(total, 2),
                },
                description="DRG 临界短住院 + 短期再入院",
            )],
            related_claims=[i["claim_id"] for i in readmits][:30],
            suggested_action="核对是否同一病程被拆分为多次住院以重复结算",
            detected_at=_now(),
        ))
    return leads


def _service_skimming(claims: list[dict]) -> list[Lead]:
    """A fund-level signal: an org whose CMI is a low outlier may be pushing
    severe cases away (inverse of upcoding). Reported at lower severity."""
    by_org = _org_inpatients(claims)
    if len(by_org) < 3:
        return []
    org_cmi = {}
    for org, items in by_org.items():
        weights = [i.get("drg_weight") or 0 for i in items if i.get("drg_weight")]
        org_cmi[org] = mean(weights) if weights else 0.0
    cmi_values = list(org_cmi.values())
    med = percentile(cmi_values, 50)
    leads: list[Lead] = []
    for org, cmi in org_cmi.items():
        if cmi >= med or cmi <= 0:
            continue
        z = zscore(cmi, cmi_values)
        if z <= -1.2:
            items = by_org[org]
            score = round(min(60.0, 25 + abs(z) * 10), 1)
            org_name = items[0].get("org_name", org)
            leads.append(Lead(
                id=f"LEAD-DRG-SKIM-{org}",
                module="drg_auditor",
                lead_type="service_skimming",
                org_id=org, org_name=org_name,
                risk_score=score,
                severity=severity_from_score(score),
                description=(
                    f"「{org_name}」住院 CMI {cmi:.2f} 显著偏低（中位 {med:.2f}），"
                    "疑存在推诿重症/挑拣轻症病例。"
                ),
                evidence=[LeadEvidence(
                    kind="stat", metrics={
                        "org_cmi": round(cmi, 3),
                        "peer_median_cmi": round(med, 3),
                        "z_score": round(z, 2),
                    },
                    description="机构 CMI 偏低（推诿信号）",
                )],
                related_claims=[i["claim_id"] for i in items][:20],
                suggested_action="核查重症病例接收率，评估是否存在服务推诿",
                detected_at=_now(),
            ))
    return leads
