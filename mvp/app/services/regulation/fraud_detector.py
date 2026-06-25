"""F10 — Fraud behavior detection (赛道方向③⑤).

Rule + statistic based detection of five common insurance-fraud patterns.
Each detection is explainable: a Lead carries the concrete data evidence
(and, when the claim involves a drug, can be cross-verified against KnowS
evidence by the orchestrator layer — kept optional to avoid coupling here).

Patterns:
  - swap_high_value_drug   : expensive auxiliary drug with a mismatched dx
  - inflated_frequency     : drug cost far above the peer median for same drug+dx
  - split_hospitalization  : unplanned inpatient readmission within 15 days
  - bed_renting            : long LOS with disproportionately low daily cost
  - referral_kickback      : a doctor whose patients cluster abnormally at one org
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime

from app.models.settlement import Lead, LeadEvidence
from app.services.regulation.stats_utils import (
    mean, percentile, risk_from_z, severity_from_score, zscore,
)

# Auxiliary/expensive drug classes that are frequent swap targets.
_AUX_DRUGS = [
    "神经节苷脂", "血栓通", "脑蛋白水解物", "鹿瓜多肽", "喜炎平",
    "单唾液酸", "注射用血栓", "脑蛋白",
]


def _now() -> str:
    return datetime.utcnow().isoformat()


def detect_fraud(claims: list[dict]) -> list[Lead]:
    leads: list[Lead] = []
    leads.extend(_swap_high_value(claims))
    leads.extend(_inflated_frequency(claims))
    leads.extend(_split_hospitalization(claims))
    leads.extend(_bed_renting(claims))
    leads.extend(_referral_kickback(claims))

    # de-dup by (lead_type, org, doctor, drug)
    seen: dict[tuple, Lead] = {}
    for l in leads:
        key = (l.lead_type, l.org_id or "", l.doctor_id or "", l.drug or "")
        prev = seen.get(key)
        if prev is None or l.risk_score > prev.risk_score:
            seen[key] = l
    return sorted(seen.values(), key=lambda l: l.risk_score, reverse=True)


def _swap_high_value(claims: list[dict]) -> list[Lead]:
    """Expensive auxiliary drug billed under a non-indication diagnosis.

    High-cost auxiliary injectables are frequent swap/over-prescription targets
    regardless of diagnosis. We flag any org whose spend on these drugs is a
    high outlier vs peers (the drug itself + cost is the signal, not the dx).
    """
    leads: list[Lead] = []
    # per-org spend on auxiliary drugs
    org_aux_spend: dict[str, float] = defaultdict(float)
    org_aux_claims: dict[str, list[dict]] = defaultdict(list)
    org_total_claims: dict[str, int] = defaultdict(int)
    for c in claims:
        org = c.get("org_id", "?")
        org_total_claims[org] += 1
        drug = c.get("drug_name") or ""
        cost = c.get("drug_total_cost_cny", 0) or 0
        if any(a in drug for a in _AUX_DRUGS) and cost >= 200:
            org_aux_spend[org] += cost
            org_aux_claims[org].append(c)

    if len(org_aux_spend) < 2:
        return leads
    spends = list(org_aux_spend.values())
    med = percentile(spends, 50)
    for org, total in org_aux_spend.items():
        if total <= med or total < 500:
            continue
        z = zscore(total, spends)
        if z < 1.0:
            continue
        items = org_aux_claims[org]
        score = risk_from_z(z, scale=28)
        org_name = items[0].get("org_name", org)
        leads.append(Lead(
            id=f"LEAD-FRAUD-SWAP-{org}",
            module="fraud_detector",
            lead_type="swap_high_value_drug",
            org_id=org, org_name=org_name,
            drug="高价辅助药",
            risk_score=score,
            severity=severity_from_score(score),
            description=(
                f"「{org_name}」高价辅助注射剂累计 ¥{total:,.0f}（{len(items)} 笔），"
                f"显著高于同级机构中位 ¥{med:,.0f}（z={z:+.1f}），"
                "疑为串换/适应症不符的高额辅助用药套保。"
            ),
            evidence=[LeadEvidence(
                kind="stat", metrics={
                    "org_spend": round(total, 2),
                    "peer_median": round(med, 2),
                    "z_score": round(z, 2),
                    "claim_count": len(items),
                    "drugs": list({i.get("drug_name") for i in items})[:5],
                },
                description="机构高价辅助药支出 vs 同级机构（z-score）",
            )],
            related_claims=[i["claim_id"] for i in items][:30],
            suggested_action="追回相关费用，调取药品出入库台账核对实发量，约谈机构负责人",
            detected_at=_now(),
        ))
    return leads


def _inflated_frequency(claims: list[dict]) -> list[Lead]:
    """Drug cost per (drug,dx) far above the peer median → inflated billing."""
    # baseline cost per (drug, dx)
    group_cost: dict[tuple[str, str], list[float]] = defaultdict(list)
    for c in claims:
        drug = c.get("drug_name") or "?"
        dx = (c.get("diagnosis_icd10") or "?")[:6]
        group_cost[(drug, dx)].append(c.get("drug_total_cost_cny", 0) or 0)

    leads: list[Lead] = []
    flagged: dict[tuple, list[dict]] = defaultdict(list)
    for c in claims:
        drug = c.get("drug_name") or "?"
        dx = (c.get("diagnosis_icd10") or "?")[:6]
        costs = group_cost.get((drug, dx))
        if not costs or len(costs) < 4:
            continue
        med = percentile(costs, 50)
        if med <= 0:
            continue
        cost = c.get("drug_total_cost_cny", 0) or 0
        if cost >= med * 3:  # >=3x peer median
            flagged[(c.get("org_id", "?"), c.get("doctor_id", "?"), drug)].append(
                (c, cost, med)
            )

    for (org, doc, drug), items in flagged.items():
        if len(items) < 2:
            continue
        ratios = [cost / max(med, 1) for _, cost, med in items]
        avg_ratio = mean(ratios)
        z = zscore(avg_ratio, [1.0]) if False else avg_ratio  # ratio itself is the signal
        score = round(min(100.0, 30 + 18 * min(avg_ratio, 5)), 1)
        org_name = items[0][0].get("org_name", org)
        doc_name = items[0][0].get("doctor_name", doc)
        leads.append(Lead(
            id=f"LEAD-FRAUD-INFL-{org}-{doc}-{drug[:6]}",
            module="fraud_detector",
            lead_type="inflated_frequency",
            org_id=org, org_name=org_name,
            doctor_id=doc, doctor_name=doc_name,
            drug=drug,
            risk_score=score,
            severity=severity_from_score(score),
            description=(
                f"「{org_name}」{doc_name} 开具「{drug}」{len(items)} 笔，"
                f"单笔费用约为同病种中位数 {avg_ratio:.1f} 倍，疑为虚记/多记费用。"
            ),
            evidence=[LeadEvidence(
                kind="stat", metrics={
                    "claim_count": len(items),
                    "avg_ratio_vs_median": round(avg_ratio, 2),
                    "peer_median_cost": round(items[0][2], 2),
                },
                description="单笔药品费用 vs 同病种中位数（倍率检验）",
            )],
            related_claims=[i[0]["claim_id"] for i in items][:30],
            suggested_action="核对处方量与实发量，核查是否存在拆分计费/虚记次数",
            detected_at=_now(),
        ))
    return leads


def _split_hospitalization(claims: list[dict]) -> list[Lead]:
    """Unplanned inpatient readmission within 15 days → split billing."""
    leads: list[Lead] = []
    # find claims flagged readmit_within_15d, group by (org, case)
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for c in claims:
        if c.get("readmit_within_15d") and c.get("visit_type") == "inpatient":
            groups[(c.get("org_id", "?"), c.get("case_id", "?"))].append(c)

    # roll up to org-level
    org_counts: dict[str, list[dict]] = defaultdict(list)
    for (org, _case), items in groups.items():
        org_counts[org].extend(items)

    for org, items in org_counts.items():
        if len(items) < 1:
            continue
        total = sum(i.get("insurance_paid_cny", 0) for i in items)
        score = round(min(100.0, 50 + len(items) * 12), 1)
        org_name = items[0].get("org_name", org)
        leads.append(Lead(
            id=f"LEAD-FRAUD-SPLIT-{org}",
            module="fraud_detector",
            lead_type="split_hospitalization",
            org_id=org, org_name=org_name,
            risk_score=score,
            severity=severity_from_score(score),
            description=(
                f"「{org_name}」存在 {len(items)} 笔 15 日内非计划再入院，"
                f"涉及医保支付 ¥{total:,.0f}，疑为分解住院重复收费。"
            ),
            evidence=[LeadEvidence(
                kind="rule", metrics={
                    "readmit_count": len(items),
                    "total_insurance_paid": round(total, 2),
                    "window_days": 15,
                },
                description="15日内非计划再入院（分解住院规则）",
            )],
            related_claims=[i["claim_id"] for i in items][:30],
            suggested_action="核对病程记录，判定是否同一病程被拆分为多次住院结算",
            detected_at=_now(),
        ))
    return leads


def _bed_renting(claims: list[dict]) -> list[Lead]:
    """Long LOS but daily cost far below the inpatient norm → bed renting."""
    leads: list[Lead] = []
    flagged: dict[str, list[dict]] = defaultdict(list)
    for c in claims:
        if c.get("visit_type") != "inpatient":
            continue
        los = c.get("los_days") or 0
        total = c.get("total_cost_cny", 0) or 0
        if los >= 20 and total > 0:
            daily = total / los
            if daily < 250:  # inpatient daily cost suspiciously low
                c["_daily_cost"] = round(daily, 2)
                flagged[c.get("org_id", "?")].append(c)

    for org, items in flagged.items():
        if len(items) < 1:
            continue
        avg_los = mean([i.get("los_days", 0) for i in items])
        score = round(min(100.0, 40 + len(items) * 15), 1)
        org_name = items[0].get("org_name", org)
        leads.append(Lead(
            id=f"LEAD-FRAUD-BED-{org}",
            module="fraud_detector",
            lead_type="bed_renting",
            org_id=org, org_name=org_name,
            risk_score=score,
            severity=severity_from_score(score),
            description=(
                f"「{org_name}」{len(items)} 笔住院均超长（均 {avg_los:.0f} 天）"
                f"但日均费用仅 ¥{items[0]['_daily_cost']}，疑为挂床住院/低效住院套取医保。"
            ),
            evidence=[LeadEvidence(
                kind="rule", metrics={
                    "claim_count": len(items),
                    "avg_los_days": round(avg_los, 1),
                    "daily_cost": items[0]["_daily_cost"],
                    "threshold_daily": 250,
                },
                description="超长住院 + 异常低日均费用（挂床规则）",
            )],
            related_claims=[i["claim_id"] for i in items][:30],
            suggested_action="核查住院期间每日诊疗记录，核实患者是否实际在院",
            detected_at=_now(),
        ))
    return leads


def _referral_kickback(claims: list[dict]) -> list[Lead]:
    """A doctor whose cases cluster abnormally at one receiving org.

    Simplified: a doctor whose inpatient referral share to a specific org is
    an outlier. With this synthetic dataset we approximate by flagging doctors
    whose case volume at the problem org is a high outlier vs their peers.
    """
    # doctor inpatient counts per org
    doc_org: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for c in claims:
        if c.get("visit_type") != "inpatient":
            continue
        doc_org[c.get("doctor_id", "?")][c.get("org_id", "?")] += 1

    if not doc_org:
        return []
    # total inpatient per doctor
    doc_totals = {d: sum(orgs.values()) for d, orgs in doc_org.items()}
    totals = list(doc_totals.values())
    if len(totals) < 3:
        return []
    med = percentile(totals, 50)

    leads: list[Lead] = []
    for doc, orgs in doc_org.items():
        total = doc_totals[doc]
        if total < 3:
            continue
        z = zscore(float(total), [float(t) for t in totals])
        if z >= 2.0:
            top_org = max(orgs.items(), key=lambda kv: kv[1])
            if top_org[1] >= 2:
                score = risk_from_z(z)
                org_name = next(
                    (c["org_name"] for c in claims if c.get("org_id") == top_org[0]),
                    top_org[0])
                doc_name = next(
                    (c["doctor_name"] for c in claims if c.get("doctor_id") == doc), doc)
                leads.append(Lead(
                    id=f"LEAD-FRAUD-REF-{doc}",
                    module="fraud_detector",
                    lead_type="referral_kickback",
                    org_id=top_org[0], org_name=org_name,
                    doctor_id=doc, doctor_name=doc_name,
                    risk_score=score,
                    severity=severity_from_score(score),
                    description=(
                        f"{doc_name} 集中向「{org_name}」转诊住院 {top_org[1]} 笔，"
                        f"住院总量 {total} 显著高于同侪，建议核查是否存在转诊回流/回扣。"
                    ),
                    evidence=[LeadEvidence(
                        kind="stat", metrics={
                            "doctor_inpatient_total": total,
                            "peer_median": round(med),
                            "z_score": round(z, 2),
                            "top_org_share": top_org[1],
                        },
                        description="医生住院转诊量 vs 同侪（z-score）",
                    )],
                    related_claims=[c["claim_id"] for c in claims
                                    if c.get("doctor_id") == doc][:30],
                    suggested_action="核查该医生转诊去向与费用回流，调取转诊记录",
                    detected_at=_now(),
                ))
    return leads
