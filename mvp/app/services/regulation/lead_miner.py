"""F9 — Violation lead mining (赛道方向②).

Pure-stdlib statistical mining over settlement claims to surface suspicious
clusters proactively. Emits `Lead` records. Four detection families:

  - drug_dx_anomaly    : a (drug × diagnosis) combo that is far more frequent
                         at one org than the cross-org baseline (z-score).
  - doctor_outlier     : a doctor whose prescription of some drug is at the
                         extreme tail of their peers (IQR outlier).
  - org_cost_outlier   : a (org × DRG) avg cost sitting above the P95 of peers.
  - drug_surge         : a drug whose month-over-month volume jumped >50%.

All detectors are deterministic and explainable: each Lead carries the metric
and the baseline it was compared against, so an auditor can reproduce it.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from typing import Any

from app.models.settlement import Lead, LeadEvidence
from app.services.regulation.stats_utils import (
    is_outlier_iqr, mean, percentile, risk_from_z, severity_from_score, zscore,
)


def _now() -> str:
    return datetime.utcnow().isoformat()


def _lead_id(prefix: str, *parts: str) -> str:
    return "LEAD-" + "-".join([prefix, *[p[:12] for p in parts if p]])


def mine_leads(claims: list[dict]) -> list[Lead]:
    """Run all lead miners; return de-duplicated Leads sorted by risk_score."""
    leads: list[Lead] = []
    leads.extend(_drug_dx_anomaly(claims))
    leads.extend(_doctor_outlier(claims))
    leads.extend(_org_cost_outlier(claims))
    leads.extend(_drug_surge(claims))

    # de-dup by (lead_type, org_id, doctor_id, drug) keeping highest score
    seen: dict[tuple, Lead] = {}
    for l in leads:
        key = (l.lead_type, l.org_id or "", l.doctor_id or "", l.drug or "")
        prev = seen.get(key)
        if prev is None or l.risk_score > prev.risk_score:
            seen[key] = l
    return sorted(seen.values(), key=lambda l: l.risk_score, reverse=True)


def _drug_dx_anomaly(claims: list[dict]) -> list[Lead]:
    """(drug × dx) frequency at an org vs cross-org baseline."""
    # global baseline: count per (drug,dx) across all orgs
    global_count: dict[tuple[str, str], int] = defaultdict(int)
    org_combo_count: dict[tuple[str, str, str], int] = defaultdict(int)
    org_claims: dict[str, int] = defaultdict(int)
    for c in claims:
        org = c.get("org_id") or "?"
        drug = c.get("drug_name") or "?"
        dx = (c.get("diagnosis_icd10") or "?")[:6]
        global_count[(drug, dx)] += 1
        org_combo_count[(org, drug, dx)] += 1
        org_claims[org] += 1

    # For each (org, drug, dx), compare its share to the average share across orgs.
    leads: list[Lead] = []
    # build per-combo share distribution across orgs
    combo_org_shares: dict[tuple[str, str], list[float]] = defaultdict(list)
    for (org, drug, dx), cnt in org_combo_count.items():
        denom = org_claims[org] or 1
        combo_org_shares[(drug, dx)].append(cnt / denom)

    for (org, drug, dx), cnt in org_combo_count.items():
        shares = combo_org_shares.get((drug, dx), [])
        if len(shares) < 3:
            continue
        share = cnt / (org_claims[org] or 1)
        z = zscore(share, shares)
        if z >= 2.5 and cnt >= 2:  # notably above peers + enough volume
            score = risk_from_z(z)
            org_name = next((c["org_name"] for c in claims if c.get("org_id") == org), org)
            related = [c["claim_id"] for c in claims
                       if c.get("org_id") == org and c.get("drug_name") == drug]
            leads.append(Lead(
                id=_lead_id("DX", org, drug, dx),
                module="lead_miner",
                lead_type="drug_dx_anomaly",
                org_id=org, org_name=org_name,
                drug=drug,
                risk_score=score,
                severity=severity_from_score(score),
                description=(
                    f"「{org_name}」在诊断 {dx} 下使用「{drug}」的占比 "
                    f"{share:.1%}，显著高于同级机构均值（z={z:+.1f}），"
                    "疑存在用药指征把控不严或利益输送。"
                ),
                evidence=[LeadEvidence(
                    kind="stat", metrics={
                        "org_share": round(share, 4),
                        "peer_mean": round(mean(shares), 4),
                        "z_score": round(z, 2),
                        "claim_count": cnt,
                    },
                    description="该机构该组合处方占比 vs 同级机构均值（z-score 检验）",
                )],
                related_claims=related[:20],
                detected_at=_now(),
            ))
    return leads


def _doctor_outlier(claims: list[dict]) -> list[Lead]:
    """A doctor prescribing a drug far more than peers in the same org."""
    # peer group = same org; metric = count of (doctor, drug)
    org_doctor_drug: dict[str, dict[str, dict[str, int]]] = defaultdict(
        lambda: defaultdict(lambda: defaultdict(int))
    )
    for c in claims:
        org = c.get("org_id") or "?"
        doc = c.get("doctor_id") or "?"
        drug = c.get("drug_name") or "?"
        org_doctor_drug[org][drug][doc] += 1

    leads: list[Lead] = []
    for org, drugs in org_doctor_drug.items():
        for drug, doc_counts in drugs.items():
            if len(doc_counts) < 3:
                continue
            counts = list(doc_counts.values())
            for doc, cnt in doc_counts.items():
                if is_outlier_iqr(float(cnt), [float(c) for c in counts], k=3.0):
                    z = zscore(float(cnt), [float(c) for c in counts])
                    score = risk_from_z(z)
                    org_name = next(
                        (c["org_name"] for c in claims if c.get("org_id") == org), org)
                    doc_name = next(
                        (c["doctor_name"] for c in claims if c.get("doctor_id") == doc), doc)
                    related = [c["claim_id"] for c in claims
                               if c.get("doctor_id") == doc and c.get("drug_name") == drug]
                    leads.append(Lead(
                        id=_lead_id("DOC", org, doc, drug),
                        module="lead_miner",
                        lead_type="doctor_outlier",
                        org_id=org, org_name=org_name,
                        doctor_id=doc, doctor_name=doc_name,
                        drug=drug,
                        risk_score=score,
                        severity=severity_from_score(score),
                        description=(
                            f"「{org_name}」{doc_name} 开具「{drug}」{cnt} 次，"
                            f"显著高于同科室同侪（中位 {percentile([float(c) for c in counts],50):.0f} 次），"
                            "建议核查是否存在开单提成或过度用药。"
                        ),
                        evidence=[LeadEvidence(
                            kind="stat", metrics={
                                "doctor_count": cnt,
                                "peer_median": round(percentile([float(c) for c in counts], 50)),
                                "z_score": round(z, 2),
                            },
                            description="该医生某药处方量 vs 同机构同侪（IQR 离群检验）",
                        )],
                        related_claims=related[:20],
                        detected_at=_now(),
                    ))
    return leads


def _org_cost_outlier(claims: list[dict]) -> list[Lead]:
    """An org's avg cost for a DRG above the P95 of peer orgs."""
    drg_org_costs: dict[str | None, dict[str, list[float]]] = defaultdict(
        lambda: defaultdict(list)
    )
    for c in claims:
        if c.get("visit_type") != "inpatient":
            continue
        drg = c.get("drg_code")
        if not drg:
            continue
        drg_org_costs[drg][c.get("org_id", "?")].append(c.get("total_cost_cny", 0))

    leads: list[Lead] = []
    for drg, org_costs in drg_org_costs.items():
        if len(org_costs) < 3:
            continue
        org_avgs = {o: mean(cs) for o, cs in org_costs.items()}
        all_avgs = list(org_avgs.values())
        p95 = percentile(all_avgs, 95)
        for org, avg in org_avgs.items():
            if avg > p95 and avg > 0 and len(org_costs[org]) >= 2:
                z = zscore(avg, all_avgs)
                score = risk_from_z(z)
                org_name = next(
                    (c["org_name"] for c in claims if c.get("org_id") == org), org)
                related = [c["claim_id"] for c in claims
                           if c.get("org_id") == org and c.get("drg_code") == drg]
                leads.append(Lead(
                    id=_lead_id("COST", org, str(drg)),
                    module="lead_miner",
                    lead_type="org_cost_outlier",
                    org_id=org, org_name=org_name,
                    risk_score=score,
                    severity=severity_from_score(score),
                    description=(
                        f"「{org_name}」DRG 组 {drg} 次均费用 ¥{avg:,.0f}，"
                        f"高于同级 P95（¥{p95:,.0f}），疑存在过度医疗或费用转嫁。"
                    ),
                    evidence=[LeadEvidence(
                        kind="stat", metrics={
                            "org_avg_cost": round(avg, 2),
                            "peer_p95": round(p95, 2),
                            "z_score": round(z, 2),
                            "case_count": len(org_costs[org]),
                        },
                        description="该机构该 DRG 次均费用 vs 同级机构 P95",
                    )],
                    related_claims=related[:20],
                    detected_at=_now(),
                ))
    return leads


def _drug_surge(claims: list[dict]) -> list[Lead]:
    """A drug whose total claimed volume (cost) jumped >50% month over month."""
    # group by (drug, month)
    drug_month_cost: dict[str, dict[str, float]] = defaultdict(
        lambda: defaultdict(float)
    )
    for c in claims:
        drug = c.get("drug_name") or "?"
        month = (c.get("visit_date") or "")[:7]
        if month:
            drug_month_cost[drug][month] += c.get("drug_total_cost_cny", 0) or 0

    leads: list[Lead] = []
    for drug, monthly in drug_month_cost.items():
        months = sorted(monthly.keys())
        if len(months) < 2:
            continue
        prev_m, cur_m = months[-2], months[-1]
        prev_v, cur_v = monthly[prev_m], monthly[cur_m]
        if prev_v <= 0 or cur_v <= 0:
            continue
        growth = (cur_v - prev_v) / prev_v
        if growth >= 0.5:  # >50% MoM surge
            # risk scales with growth
            import math
            score = round(min(100.0, 35 + 40 * (1 - math.exp(-1.5 * growth))), 1)
            org_name = "（多机构）"
            related = [c["claim_id"] for c in claims
                       if c.get("drug_name") == drug and (c.get("visit_date") or "").startswith(cur_m)]
            leads.append(Lead(
                id=_lead_id("SURGE", drug, cur_m),
                module="lead_miner",
                lead_type="drug_surge",
                drug=drug,
                org_name=org_name,
                risk_score=score,
                severity=severity_from_score(score),
                description=(
                    f"「{drug}」{cur_m} 费用 ¥{cur_v:,.0f} 较 {prev_m}（¥{prev_v:,.0f}）"
                    f"环比 +{growth:.0%}，用量激增，建议核查是否存在集采违规或异常推广。"
                ),
                evidence=[LeadEvidence(
                    kind="stat", metrics={
                        "prev_month": prev_m, "cur_month": cur_m,
                        "prev_cost": round(prev_v, 2), "cur_cost": round(cur_v, 2),
                        "growth": round(growth, 3),
                    },
                    description="该药月度费用环比突变",
                )],
                related_claims=related[:20],
                detected_at=_now(),
            ))
    return leads
