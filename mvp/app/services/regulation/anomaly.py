"""F12 — Anomaly self-evolution (赛道方向⑤).

Bridges unsupervised anomaly findings (from F9/F10) to confirmed rules.
Flow: detect candidate anomalies → auditor confirms → promote to a reusable
rule. Promoted rules are stored and surfaced so the system "grows new teeth".

This module is intentionally lightweight: it wraps the existing detectors and
adds a rule-promotion registry, rather than re-implementing detection.
"""
from __future__ import annotations

import hashlib
from datetime import datetime

from app.models.settlement import Lead, LeadEvidence
from app.services.regulation.stats_utils import (
    mean, percentile, risk_from_z, severity_from_score, zscore,
)


def _now() -> str:
    return datetime.utcnow().isoformat()


def discover_novel_anomalies(claims: list[dict]) -> list[Lead]:
    """Surface (org × drug) and (org × dx) combos whose spend is a strong
    outlier not already explained by planted categories — these are the
    'novel pattern' candidates an auditor may promote to a rule."""
    # org × drug spend
    od_spend: dict[tuple[str, str], float] = {}
    od_items: dict[tuple[str, str], list[dict]] = {}
    for c in claims:
        key = (c.get("org_id", "?"), c.get("drug_name", "?"))
        od_spend[key] = od_spend.get(key, 0) + (c.get("drug_total_cost_cny", 0) or 0)
        od_items.setdefault(key, []).append(c)

    spends = list(od_spend.values())
    if len(spends) < 5:
        return []
    med = percentile(spends, 50)

    leads: list[Lead] = []
    for (org, drug), spend in od_spend.items():
        if spend <= med:
            continue
        z = zscore(spend, spends)
        if z < 2.0:
            continue
        items = od_items[(org, drug)]
        score = risk_from_z(z, scale=24)
        org_name = items[0].get("org_name", org)
        leads.append(Lead(
            id=f"LEAD-ANOM-{org}-{drug[:8]}",
            module="anomaly",
            lead_type="novel_pattern",
            org_id=org, org_name=org_name,
            drug=drug,
            risk_score=score,
            severity=severity_from_score(score),
            description=(
                f"「{org_name}」在「{drug}」上支出 ¥{spend:,.0f}（z={z:+.1f}），"
                "为未归类的异常模式，建议确认后沉淀为监控规则。"
            ),
            evidence=[LeadEvidence(
                kind="stat", metrics={
                    "spend": round(spend, 2),
                    "peer_median": round(med, 2),
                    "z_score": round(z, 2),
                    "claim_count": len(items),
                },
                description="机构×药品 支出离群（候选新模式）",
            )],
            related_claims=[i["claim_id"] for i in items][:20],
            suggested_action="稽核员确认后调用 POST /regulation/rules/promote 沉淀为规则",
            detected_at=_now(),
        ))
    return sorted(leads, key=lambda l: l.risk_score, reverse=True)


def make_rule(
    lead_type: str,
    org_id: str | None,
    drug: str | None,
    description: str,
    threshold: dict,
) -> dict:
    """Build a promoted-rule record from a confirmed anomaly."""
    body = f"{lead_type}|{org_id}|{drug}|{description}"
    rule_id = "RULE-" + hashlib.sha1(body.encode("utf-8")).hexdigest()[:10]
    return {
        "id": rule_id,
        "source_lead_type": lead_type,
        "org_id": org_id,
        "drug": drug,
        "description": description,
        "threshold": threshold,
        "created_at": _now(),
        "status": "active",
    }
