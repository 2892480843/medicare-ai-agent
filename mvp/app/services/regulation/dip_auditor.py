"""F11(DIP) — DIP（按病种分值付费）监管 (赛道方向④).

DRG 看原始权重(CMI)；DIP 看「病种分值 vs 实际成本」的性价比博弈，是另一套经济
激励，故单列。数据无原生病种分值字段时，用 DRG 权重作为病种分值代理，核心指标是
**分值密度 = 病种分值(权重) / 每万元实际成本**：分值高、成本低 = 用分值套利。

  - dip_point_inflation  : 机构平均分值密度高离群 → 高靠病种分值（分值相对成本虚高）
  - dip_surplus_admission: 低成本(<中位) + 高分值(>中位) 住院 → 结余冲动低标入院

与 DRG 的区别：DRG 高编看「CMI 绝对值高」；DIP 看「分值相对成本虚高」——CMI 高但成本
也高是正常收治复杂病例，CMI/分值高而成本低才是 DIP 套利信号。
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime

from app.models.settlement import Lead, LeadEvidence
from app.services.regulation.stats_utils import (
    mean, percentile, risk_from_z, severity_from_score, zscore,
)

_MODULE = "dip_auditor"


def _now() -> str:
    return datetime.utcnow().isoformat()


def _point_density(c: dict) -> float | None:
    """病种分值密度 ≈ 权重(病种分值代理) / 每万元成本。高 = 分值相对成本虚高。"""
    w = c.get("drg_weight") or 0
    cost = c.get("total_cost_cny") or 0
    if w <= 0 or cost <= 0:
        return None
    return w / (cost / 10000.0)


def _org_inpatients(claims: list[dict]) -> dict[str, list[dict]]:
    by_org: dict[str, list[dict]] = defaultdict(list)
    for c in claims:
        if c.get("visit_type") == "inpatient":
            by_org[c.get("org_id", "?")].append(c)
    return by_org


def audit_dip(claims: list[dict]) -> list[Lead]:
    leads: list[Lead] = []
    leads.extend(_dip_point_inflation(claims))
    leads.extend(_dip_surplus_admission(claims))
    seen: dict[tuple, Lead] = {}
    for l in leads:
        key = (l.lead_type, l.org_id or "")
        if key not in seen or l.risk_score > seen[key].risk_score:
            seen[key] = l
    return sorted(seen.values(), key=lambda l: l.risk_score, reverse=True)


def _dip_point_inflation(claims: list[dict]) -> list[Lead]:
    by_org = _org_inpatients(claims)
    if len(by_org) < 3:
        return []
    org_density: dict[str, float] = {}
    for org, items in by_org.items():
        ds = [d for c in items if (d := _point_density(c)) is not None]
        if ds:
            org_density[org] = mean(ds)
    if len(org_density) < 3:
        return []
    vals = list(org_density.values())
    med = percentile(vals, 50)
    leads: list[Lead] = []
    for org, dens in org_density.items():
        if dens <= med:
            continue
        z = zscore(dens, vals)
        if z < 1.2:
            continue
        items = by_org[org]
        score = risk_from_z(z, scale=30)
        name = items[0].get("org_name", org)
        leads.append(Lead(
            id=f"LEAD-DIP-INFL-{org}", module=_MODULE, lead_type="dip_point_inflation",
            org_id=org, org_name=name, risk_score=score, severity=severity_from_score(score),
            description=(
                f"「{name}」住院病例分值密度 {dens:.2f}（权重/万元），显著高于同级中位 "
                f"{med:.2f}（z={z:+.1f}），疑高靠病种分值、分值相对成本虚高。"
            ),
            evidence=[LeadEvidence(kind="stat", metrics={
                "org_point_density": round(dens, 3), "peer_median": round(med, 3),
                "z_score": round(z, 2), "case_count": len(items),
            }, description="机构分值密度(权重/万元成本) vs 同级中位（z-score）")],
            related_claims=[i["claim_id"] for i in items][:30],
            suggested_action="核对病种入组是否高靠分值，比对病种分值与实际资源消耗",
            detected_at=_now(),
        ))
    return leads


def _dip_surplus_admission(claims: list[dict]) -> list[Lead]:
    by_org = _org_inpatients(claims)
    costs = [
        c.get("total_cost_cny") or 0
        for items in by_org.values() for c in items
        if (c.get("total_cost_cny") or 0) > 0
    ]
    weights = [
        c.get("drg_weight") or 0
        for items in by_org.values() for c in items
        if (c.get("drg_weight") or 0) > 0
    ]
    if not costs or not weights:
        return []
    cmed = percentile(costs, 50)
    wmed = percentile(weights, 50)
    leads: list[Lead] = []
    for org, items in by_org.items():
        flagged = [
            c for c in items
            if 0 < (c.get("total_cost_cny") or 0) < cmed and (c.get("drg_weight") or 0) > wmed
        ]
        if len(flagged) < 2:
            continue
        total = sum(c.get("insurance_paid_cny", 0) for c in flagged)
        score = round(min(100.0, 45 + len(flagged) * 12), 1)
        name = items[0].get("org_name", org)
        leads.append(Lead(
            id=f"LEAD-DIP-SURP-{org}", module=_MODULE, lead_type="dip_surplus_admission",
            org_id=org, org_name=name, risk_score=score, severity=severity_from_score(score),
            description=(
                f"「{name}」{len(flagged)} 笔低成本(<中位)却高分值(>中位)住院，涉医保支付 "
                f"¥{total:,.0f}，疑为获取病种分值结余的结余冲动低标入院。"
            ),
            evidence=[LeadEvidence(kind="rule", metrics={
                "case_count": len(flagged), "cost_median": round(cmed, 2),
                "weight_median": round(wmed, 3), "total_paid": round(total, 2),
            }, description="低成本(<中位) × 高病种分值(权重>中位) 住院")],
            related_claims=[c["claim_id"] for c in flagged][:30],
            suggested_action="核对入院指征与病种入组，判断是否为分值结余而低标入院",
            detected_at=_now(),
        ))
    return leads
