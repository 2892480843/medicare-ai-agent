"""Pure aggregation functions shared by every storage backend.

Both the JSON store (``AuditStore``) and ``PostgresStore`` feed their rows
through these, so dashboard / regulation KPIs can never diverge between
backends. Inputs are plain lists of dicts; no I/O here.
"""
from __future__ import annotations


def compute_stats(audits: list[dict]) -> dict:
    """Audit dashboard KPIs (F8) from a list of audit dicts."""
    total_audits = len(audits)
    total_violations = sum(a.get("violations_count", 0) for a in audits)
    total_amount = sum(a.get("total_amount_cny", 0) or 0 for a in audits)

    type_counter: dict[str, int] = {}
    sev_counter: dict[str, int] = {}
    drug_counter: dict[str, dict] = {}
    durations: list[float] = []

    for a in audits:
        durations.append(a.get("duration_ms", 0) or 0)
        for v in a.get("violations", []):
            t = v.get("type", "unknown")
            s = v.get("severity", "unknown")
            d = v.get("drug", "unknown")
            type_counter[t] = type_counter.get(t, 0) + 1
            sev_counter[s] = sev_counter.get(s, 0) + 1
            drug_counter.setdefault(d, {"count": 0, "amount": 0})
            drug_counter[d]["count"] += 1
            drug_counter[d]["amount"] += v.get("estimated_amount_cny") or 0

    top_drugs = sorted(
        [{"drug": d, **stats} for d, stats in drug_counter.items()],
        key=lambda x: -x["count"],
    )[:10]

    day_viol: dict[str, int] = {}
    day_audits: dict[str, int] = {}
    day_amount: dict[str, float] = {}
    for a in audits:
        day = (a.get("audited_at") or "")[:10]
        if day:
            day_viol[day] = day_viol.get(day, 0) + a.get("violations_count", 0)
            day_audits[day] = day_audits.get(day, 0) + 1
            day_amount[day] = day_amount.get(day, 0) + (a.get("total_amount_cny", 0) or 0)
    by_day = sorted(
        [
            {
                "date": d,
                "violations": day_viol[d],
                "audits": day_audits.get(d, 0),
                "amount": round(day_amount.get(d, 0), 2),
            }
            for d in day_viol
        ],
        key=lambda x: x["date"],
    )

    avg_duration = sum(durations) / len(durations) if durations else 0

    return {
        "total_audits": total_audits,
        "total_violations": total_violations,
        "total_amount_cny": total_amount,
        "avg_duration_ms": avg_duration,
        "by_type": [
            {"type": k, "count": v}
            for k, v in sorted(type_counter.items(), key=lambda kv: -kv[1])
        ],
        "by_severity": [{"severity": k, "count": v} for k, v in sev_counter.items()],
        "top_drugs": top_drugs,
        "by_day": by_day,
    }


# lead_type → 监管域 bucket
_CAT_MAP = {
    "swap_high_value_drug": "骗保行为", "inflated_frequency": "骗保行为",
    "split_hospitalization": "骗保行为", "bed_renting": "骗保行为",
    "referral_kickback": "骗保行为",
    "drg_upcoding": "DRG违规", "low_bar_admission": "DRG违规",
    "service_skimming": "DRG违规",
    "dip_point_inflation": "DRG违规", "dip_surplus_admission": "DRG违规",
    "dip_severe_pushout": "DRG违规",
    "drug_dx_anomaly": "用药违规", "doctor_outlier": "用药违规",
    "org_cost_outlier": "用药违规", "drug_surge": "用药违规",
    "novel_pattern": "异常线索",
}


def compute_regulation_stats(
    claims: list[dict], leads: list[dict], risk_flags: list[dict]
) -> dict:
    """Regulation KPIs (F9-F13) from settlements / leads / risk_flags dicts."""
    cat_counter: dict[str, int] = {}
    org_lead: dict[str, float] = {}
    for l in leads:
        cat = _CAT_MAP.get(l.get("lead_type", ""), "异常线索")
        cat_counter[cat] = cat_counter.get(cat, 0) + 1
        org = l.get("org_name") or l.get("org_id")
        if org:
            org_lead[org] = max(org_lead.get(org, 0), l.get("risk_score", 0))

    total_claims = len(claims)
    total_paid = sum((c.get("insurance_paid_cny", 0) or 0) for c in claims)
    total_suspect = sum(
        (c.get("insurance_paid_cny", 0) or 0)
        for c in claims
        if c.get("fraud_tag") and c["fraud_tag"] != "none"
    )
    red_yellow = sum(1 for f in risk_flags if f.get("level") in ("red", "yellow"))

    top_risky_orgs = sorted(
        [{"org": o, "score": s} for o, s in org_lead.items()],
        key=lambda x: -x["score"],
    )[:8]

    return {
        "claims_total": total_claims,
        "insurance_paid_cny": round(total_paid, 2),
        "suspect_exposure_cny": round(total_suspect, 2),
        "leads_total": len(leads),
        "by_category": [
            {"category": k, "count": v}
            for k, v in sorted(cat_counter.items(), key=lambda kv: -kv[1])
        ],
        "top_risky_orgs": top_risky_orgs,
        "risk_flags_total": len(risk_flags),
        "red_yellow_orgs": red_yellow,
    }
