"""Hit-rate evaluation for the regulation layer (F9–F13).

The settlement generator plants ~20% anomalies carrying a ground-truth
`fraud_tag` (see settlement/generator.py — anomaly_summary is literally the
"recall denominator"). This harness runs every detector over the deterministic
synthetic claims and scores them against those labels, giving the supervision
modules the same kind of numeric backing the 100-case golden eval gives audit.

Usage:
    cd mvp
    .venv/bin/python -m eval.regulation_eval
"""
from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.services.regulation.anomaly import discover_novel_anomalies
from app.services.regulation.drg_auditor import audit_drg
from app.services.regulation.fraud_detector import detect_fraud
from app.services.regulation.lead_miner import mine_leads
from app.services.regulation.risk_engine import assess_org_risk
from app.services.settlement.generator import generate_settlements

PROBLEM_ORG = "ORG-06"

# A planted fraud_tag is "caught" if a lead of one of these lead_types lands on
# the same org (or names the claim). referral_kickback is NOT planted, so it has
# no ground truth and is excluded from recall.
TAG_TO_LEADTYPES: dict[str, set[str]] = {
    "swap_high_value_drug": {"swap_high_value_drug"},
    "inflated_frequency": {"inflated_frequency"},
    "split_hospitalization": {"split_hospitalization"},
    "bed_renting": {"bed_renting"},
    "drg_upcoding": {"drg_upcoding"},
    "low_bar_admission": {"low_bar_admission"},
}

TAG_CN = {
    "swap_high_value_drug": "串换高价药",
    "inflated_frequency": "虚记多记费用",
    "split_hospitalization": "分解住院",
    "bed_renting": "挂床住院",
    "drg_upcoding": "DRG高编",
    "low_bar_admission": "低标入院",
}


def _collect(leads):
    """lead_type -> (flagged orgs, flagged claim_ids)."""
    orgs: dict[str, set] = defaultdict(set)
    claims: dict[str, set] = defaultdict(set)
    for l in leads:
        if l.org_id:
            orgs[l.lead_type].add(l.org_id)
        for cid in l.related_claims:
            claims[l.lead_type].add(cid)
    return orgs, claims


# Aggregate over many synthetic "regions" (seeds) so per-type recall is stable
# and rare planted types (DRG高编/低标入院) get enough samples to be measured.
SEEDS = list(range(2026, 2046))  # 20 independent regions


def _eval_one(claims, anomaly_fn):
    fraud = detect_fraud(claims)
    drg = audit_drg(claims)
    mined = mine_leads(claims)
    anom = anomaly_fn(claims)
    by_orgs, by_claims = _collect(fraud + drg + mined + anom)

    per_tag = {}
    for tag, ltypes in TAG_TO_LEADTYPES.items():
        planted = [c for c in claims if c["fraud_tag"] == tag]
        forgs = set().union(*(by_orgs[lt] for lt in ltypes)) if ltypes else set()
        fclaims = set().union(*(by_claims[lt] for lt in ltypes)) if ltypes else set()
        covered = sum(1 for c in planted
                      if c["org_id"] in forgs or c["claim_id"] in fclaims)
        per_tag[tag] = (len(planted), covered)

    org_risk = assess_org_risk(claims, [l.model_dump() for l in fraud],
                               [l.model_dump() for l in drg])
    cards = org_risk["cards"]
    rank = next((i for i, c in enumerate(cards, 1)
                 if c["org_id"] == PROBLEM_ORG), None)

    planted_ids = {c["claim_id"] for c in claims if c["fraud_tag"] != "none"}
    anom_ids = set()
    for l in anom:
        anom_ids.update(l.related_claims)
    hit = anom_ids & planted_ids
    return {
        "n_claims": len(claims), "per_tag": per_tag, "rank": rank,
        "top1": rank == 1, "lead_counts": (len(fraud), len(drg), len(mined), len(anom)),
        "anom_hit": len(hit), "anom_flagged": len(anom_ids), "anom_planted": len(planted_ids),
    }


def evaluate(anomaly_fn=discover_novel_anomalies, seeds=SEEDS) -> dict:
    agg_tag = {t: [0, 0] for t in TAG_TO_LEADTYPES}  # tag -> [planted, covered]
    ranks, top1s, lc = [], 0, [0, 0, 0, 0]
    anom_hit = anom_flagged = anom_planted = n_claims = 0
    for s in seeds:
        claims = [c.model_dump() for c in generate_settlements(seed=s)]
        r = _eval_one(claims, anomaly_fn)
        n_claims += r["n_claims"]
        for t, (p, c) in r["per_tag"].items():
            agg_tag[t][0] += p
            agg_tag[t][1] += c
        if r["rank"]:
            ranks.append(r["rank"])
        top1s += int(r["top1"])
        lc = [lc[i] + r["lead_counts"][i] for i in range(4)]
        anom_hit += r["anom_hit"]
        anom_flagged += r["anom_flagged"]
        anom_planted += r["anom_planted"]

    per_tag = {t: {"planted": p, "covered": c,
                   "recall": (c / p if p else None)}
               for t, (p, c) in agg_tag.items()}
    tot_p = sum(p for p, _ in agg_tag.values())
    tot_c = sum(c for _, c in agg_tag.values())
    return {
        "seeds": len(seeds),
        "claims_total": n_claims,
        "planted_total": tot_p,
        "per_tag": per_tag,
        "overall_recall": tot_c / tot_p if tot_p else 0.0,
        "lead_counts": dict(zip(
            ["fraud_detector", "drg_auditor", "lead_miner", "anomaly"], lc)),
        "problem_org_top1_rate": top1s / len(seeds),
        "problem_org_avg_rank": sum(ranks) / len(ranks) if ranks else None,
        "anomaly_recall": anom_hit / anom_planted if anom_planted else 0.0,
        "anomaly_precision": anom_hit / anom_flagged if anom_flagged else 0.0,
        "anomaly_flagged": anom_flagged,
        "planted_claim_ids_total": anom_planted,
    }


def _print(m: dict):
    print("=" * 78)
    print(f"监管命中率评测 · {m['seeds']} 个合成区域 · 结算 {m['claims_total']} 笔 · "
          f"预埋异常 {m['planted_total']} 笔")
    print("=" * 78)
    print(f"{'骗保类型':<16}{'预埋':>6}{'命中':>6}{'命中率':>10}")
    for tag, s in m["per_tag"].items():
        r = "—" if s["recall"] is None else f"{s['recall']:.0%}"
        print(f"{TAG_CN.get(tag, tag):<16}{s['planted']:>6}{s['covered']:>6}{r:>10}")
    print("-" * 78)
    print(f"{'整体命中率':<16}{'':>6}{'':>6}{m['overall_recall']:>9.0%}")
    print(f"\n各检测器产出线索数(累计): {m['lead_counts']}")
    print(f"\n问题机构识别: 康民私立医院({PROBLEM_ORG}) "
          f"列风险榜第一的比例 {m['problem_org_top1_rate']:.0%} · "
          f"平均排名 #{m['problem_org_avg_rank']:.1f}")
    print(f"\nF12 异常检测: 召回 {m['anomaly_recall']:.0%} "
          f"(标记 {m['anomaly_flagged']} 笔 / 预埋 {m['planted_claim_ids_total']} 笔) · "
          f"精确 {m['anomaly_precision']:.0%}")
    print("=" * 78)


if __name__ == "__main__":
    from app.services.regulation.iforest import detect_iforest_anomalies

    m = evaluate(anomaly_fn=detect_iforest_anomalies)
    _print(m)

    # F12 head-to-head: current z-score vs the new isolation forest
    z = evaluate(anomaly_fn=discover_novel_anomalies)
    print("\nF12 异常检测对比（无监督发现预埋异常）:")
    print(f"  z-score(原)      召回 {z['anomaly_recall']:>5.0%} · 精确 {z['anomaly_precision']:>5.0%}")
    print(f"  IsolationForest  召回 {m['anomaly_recall']:>5.0%} · 精确 {m['anomaly_precision']:>5.0%}")

    # iForest as a backstop: per-type recall — recovers what rules miss
    hit = defaultdict(int)
    tot = defaultdict(int)
    for s in SEEDS:
        cls = [c.model_dump() for c in generate_settlements(seed=s)]
        by_id = {c["claim_id"]: c for c in cls}
        for c in cls:
            if c["fraud_tag"] != "none":
                tot[c["fraud_tag"]] += 1
        flagged = set()
        for l in detect_iforest_anomalies(cls):
            flagged.update(l.related_claims)
        for cid in flagged:
            t = by_id[cid]["fraud_tag"]
            if t != "none":
                hit[t] += 1
    print("\n孤立森林按类型的兜底召回（补规则检测器的盲区）:")
    for t in TAG_TO_LEADTYPES:
        rules_r = m["per_tag"][t]["recall"]
        rs = "—" if rules_r is None else f"{rules_r:.0%}"
        ir = hit[t] / tot[t] if tot[t] else 0
        note = "  ← 规则盲区，iForest 兜底" if (rules_r == 0 and ir > 0) else ""
        print(f"  {TAG_CN.get(t, t):<10} 规则 {rs:>5} | iForest {ir:>5.0%}{note}")
