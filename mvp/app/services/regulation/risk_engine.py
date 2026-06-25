"""F13 — Fund risk surveillance & early warning (赛道方向⑥).

Computes fund-level risk indicators and org-level red/yellow cards from
settlement claims. Pure stdlib time-series (moving average + linear trend).

Outputs:
  - fund risk summary (solvency months, spend trend)
  - org risk cards (red/yellow/blue) combining fraud + DRG + cost signals
  - risk flags list (RiskFlag) for the dashboard
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime

from app.models.settlement import RiskFlag
from app.services.regulation.stats_utils import mean, percentile

# Synthetic fund endowment (CNY) for the "region" — used to derive solvency.
FUND_ENDOWMENT_CNY = 50_000_000.0
RED_SOLVENCY_MONTHS = 6.0
YELLOW_SOLVENCY_MONTHS = 9.0
SPEND_SURGE_RED = 0.20     # MoM >20%
SPEND_SURGE_YELLOW = 0.10


def _now() -> str:
    return datetime.utcnow().isoformat()


def assess_fund_risk(claims: list[dict]) -> dict:
    """Top-level fund risk summary + flags."""
    flags: list[RiskFlag] = []

    # monthly insurance spend
    month_spend: dict[str, float] = defaultdict(float)
    for c in claims:
        m = (c.get("visit_date") or "")[:7]
        if m:
            month_spend[m] += c.get("insurance_paid_cny", 0) or 0
    months = sorted(month_spend.keys())
    spend_series = [month_spend[m] for m in months]

    # 1) solvency (annualized forecast vs endowment)
    avg_monthly = mean(spend_series) if spend_series else 0.0
    # extrapolate remaining months of the year with a simple linear trend
    forecast_monthly = _forecast_next(spend_series) or avg_monthly
    annual_forecast = forecast_monthly * 12
    solvency_months = (
        FUND_ENDOWMENT_CNY / forecast_monthly if forecast_monthly > 0 else 999
    )

    fund_level = "blue"
    fund_score = 0.0
    if solvency_months < RED_SOLVENCY_MONTHS:
        fund_level, fund_score = "red", 90.0
    elif solvency_months < YELLOW_SOLVENCY_MONTHS:
        fund_level, fund_score = "yellow", 65.0

    flags.append(RiskFlag(
        id="RF-FUND-SOLVENT",
        dimension="fund_solvent",
        target_id="fund", target_name="区域统筹基金",
        level=fund_level, risk_score=fund_score,
        metric_name="可支付月数", metric_value=round(solvency_months, 1),
        threshold=RED_SOLVENCY_MONTHS,
        description=(
            f"统筹基金按当前月均支出 ¥{forecast_monthly:,.0f} 预计可支付 "
            f"{solvency_months:.1f} 个月（预警线 {RED_SOLVENCY_MONTHS:.0f} 月）。"
        ),
        detected_at=_now(),
    ))

    # 2) spend surge (latest MoM)
    surge_level = "blue"
    surge_score = 0.0
    growth = 0.0
    if len(spend_series) >= 2:
        prev, cur = spend_series[-2], spend_series[-1]
        if prev > 0:
            growth = (cur - prev) / prev
            if growth >= SPEND_SURGE_RED:
                surge_level, surge_score = "red", 85.0
            elif growth >= SPEND_SURGE_YELLOW:
                surge_level, surge_score = "yellow", 60.0
            flags.append(RiskFlag(
                id="RF-FUND-SURGE",
                dimension="spend_surge",
                target_id="fund", target_name="区域统筹基金",
                level=surge_level, risk_score=surge_score,
                metric_name="月度支出环比", metric_value=round(growth, 3),
                threshold=SPEND_SURGE_YELLOW,
                description=(
                    f"基金支出 {months[-1]} 环比 {'+' if growth>=0 else ''}{growth:.1%}"
                    f"（前月 ¥{prev:,.0f} → 本月 ¥{cur:,.0f}）。"
                ),
                detected_at=_now(),
            ))

    return {
        "fund_endowment_cny": FUND_ENDOWMENT_CNY,
        "avg_monthly_spend_cny": round(avg_monthly, 2),
        "forecast_annual_spend_cny": round(annual_forecast, 2),
        "solvency_months": round(solvency_months, 1),
        "mom_growth": round(growth, 3),
        "fund_level": fund_level,
        "monthly_series": [{"month": m, "spend": round(s, 2)}
                           for m, s in zip(months, spend_series)],
        "flags": [f.model_dump() for f in flags],
    }


def assess_org_risk(
    claims: list[dict],
    fraud_leads: list[dict] | None = None,
    drg_leads: list[dict] | None = None,
) -> dict:
    """Org-level red/yellow/blue cards aggregating spend + fraud + DRG signals."""
    fraud_leads = fraud_leads or []
    drg_leads = drg_leads or []

    # per-org spend
    org_spend: dict[str, float] = defaultdict(float)
    org_claims: dict[str, list[dict]] = defaultdict(list)
    for c in claims:
        org = c.get("org_id", "?")
        org_spend[org] += c.get("insurance_paid_cny", 0) or 0
        org_claims[org].append(c)
    spends = list(org_spend.values())
    p75 = percentile(spends, 75) if spends else 0.0
    p95 = percentile(spends, 95) if spends else 0.0

    # aggregate lead risk per org
    org_lead_score: dict[str, float] = defaultdict(float)
    for l in list(fraud_leads) + list(drg_leads):
        org = l.get("org_id")
        if org:
            org_lead_score[org] = max(org_lead_score[org], l.get("risk_score", 0))

    cards: list[dict] = []
    flags: list[RiskFlag] = []
    for org, spend in org_spend.items():
        items = org_claims[org]
        org_name = items[0].get("org_name", org) if items else org
        lead = org_lead_score.get(org, 0.0)
        # composite: spend percentile rank (0-50) + lead risk (0-50)
        spend_component = 50.0 if spend >= p95 else (30.0 if spend >= p75 else 10.0)
        lead_component = min(50.0, lead * 0.5)
        score = round(spend_component + lead_component, 1)
        level = "red" if score >= 70 else ("yellow" if score >= 45 else "blue")
        cards.append({
            "org_id": org, "org_name": org_name,
            "insurance_paid_cny": round(spend, 2),
            "claim_count": len(items),
            "lead_risk_score": round(lead, 1),
            "risk_score": score,
            "level": level,
        })
        if level in ("red", "yellow"):
            flags.append(RiskFlag(
                id=f"RF-ORG-{org}",
                dimension="org_risk",
                target_id=org, target_name=org_name,
                level=level, risk_score=score,
                metric_name="综合风险分", metric_value=score, threshold=45.0,
                description=(
                    f"「{org_name}」综合风险分 {score:.0f}"
                    f"（支出 ¥{spend:,.0f}，涉案线索风险 {lead:.0f}），"
                    f"建议{'重点飞检' if level=='red' else '专项核查'}。"
                ),
                detected_at=_now(),
            ))
    cards.sort(key=lambda c: c["risk_score"], reverse=True)
    return {"cards": cards, "flags": [f.model_dump() for f in flags]}


def _forecast_next(series: list[float]) -> float:
    """Simple linear-trend forecast of the next point (OLS on indices)."""
    n = len(series)
    if n == 0:
        return 0.0
    if n == 1:
        return series[0]
    xs = list(range(n))
    mx, my = mean([float(x) for x in xs]), mean(series)
    num = sum((xs[i] - mx) * (series[i] - my) for i in range(n))
    den = sum((xs[i] - mx) ** 2 for i in range(n))
    slope = num / den if den else 0.0
    intercept = my - slope * mx
    return max(0.0, intercept + slope * n)
