"""Isolation Forest — pure-Python, zero-dependency (F12 升级).

Implements the Liu/Ting/Zhou (2008) isolation forest: an ensemble of random
isolation trees where a point's expected path length is its anomaly signal
(anomalies isolate in fewer splits). No numpy/sklearn — keeps the project's
"runs anywhere, no extra packages" property, and is fully deterministic for
reproducible eval.

Used to surface *unknown* anomalous claims (新型骗保) that the hand-written rule
detectors (F9/F10/F11) don't have an explicit pattern for.
"""
from __future__ import annotations

import math
import random

from app.models.settlement import Lead, LeadEvidence
from app.services.regulation.stats_utils import severity_from_score

# Auxiliary/high-value injectables — being one is itself a weak anomaly feature.
_AUX_DRUGS = [
    "神经节苷脂", "血栓通", "脑蛋白", "鹿瓜多肽", "喜炎平", "单唾液酸", "参麦", "血必净",
]

# (leaf, size) | (node, feat, split, left, right)
_Tree = tuple


def _avg_path(n: int) -> float:
    """Expected unsuccessful-BST path length — the normalisation constant c(n)."""
    if n <= 1:
        return 0.0
    if n == 2:
        return 1.0
    H = math.log(n - 1) + 0.5772156649  # Euler–Mascheroni
    return 2 * H - 2 * (n - 1) / n


class IsolationForest:
    def __init__(self, n_trees: int = 120, sample_size: int = 256, seed: int = 2026):
        self.n_trees = n_trees
        self.sample_size = sample_size
        self.rng = random.Random(seed)
        self.trees: list[_Tree] = []
        self._c = 0.0

    def fit(self, X: list[tuple]) -> "IsolationForest":
        n = len(X)
        if n == 0:
            return self
        psi = min(self.sample_size, n)
        self._c = _avg_path(psi)
        max_depth = max(1, math.ceil(math.log2(psi))) if psi > 1 else 1
        self.trees = [
            self._build(self.rng.sample(X, psi) if n > psi else list(X), 0, max_depth)
            for _ in range(self.n_trees)
        ]
        return self

    def _build(self, X: list[tuple], depth: int, max_depth: int) -> _Tree:
        n = len(X)
        if depth >= max_depth or n <= 1:
            return ("leaf", n)
        feats = list(range(len(X[0])))
        self.rng.shuffle(feats)
        for f in feats:
            vals = [x[f] for x in X]
            lo, hi = min(vals), max(vals)
            if hi > lo:
                split = self.rng.uniform(lo, hi)
                left = [x for x in X if x[f] < split]
                right = [x for x in X if x[f] >= split]
                return ("node", f, split,
                        self._build(left, depth + 1, max_depth),
                        self._build(right, depth + 1, max_depth))
        return ("leaf", n)  # every feature constant → can't split

    def _path(self, x: tuple, node: _Tree, depth: int) -> float:
        if node[0] == "leaf":
            return depth + _avg_path(node[1])
        _, f, split, left, right = node
        return self._path(x, left if x[f] < split else right, depth + 1)

    def score(self, x: tuple) -> float:
        """Anomaly score in (0,1): →1 anomalous, ~0.5 normal."""
        if not self.trees or self._c <= 0:
            return 0.0
        avg = sum(self._path(x, t, 0) for t in self.trees) / len(self.trees)
        return 2 ** (-avg / self._c)


# ---- claim feature extraction + detector ----------------------------------

def _features(c: dict) -> tuple:
    los = c.get("los_days") or 0
    total = c.get("total_cost_cny", 0) or 0
    inpatient = 1.0 if c.get("visit_type") == "inpatient" else 0.0
    daily = total / los if los else total
    aux = 1.0 if any(a in (c.get("drug_name") or "") for a in _AUX_DRUGS) else 0.0
    return (
        float(c.get("drug_total_cost_cny", 0) or 0),
        float(total),
        float(c.get("insurance_paid_cny", 0) or 0),
        float(los),
        float(daily),
        float(c.get("drg_weight") or 0),
        inpatient,
        1.0 if c.get("readmit_within_15d") else 0.0,
        aux,
    )


def detect_iforest_anomalies(
    claims: list[dict], contamination: float = 0.15, seed: int = 2026,
) -> list[Lead]:
    """Score every claim with an isolation forest; flag the top
    `contamination` fraction as anomalies and roll them up into per-org Leads.
    """
    if len(claims) < 8:
        return []
    X = [_features(c) for c in claims]
    forest = IsolationForest(seed=seed).fit(X)
    scored = sorted(
        ((forest.score(x), c) for x, c in zip(X, claims)),
        key=lambda t: t[0], reverse=True,
    )
    k = max(1, int(len(claims) * contamination))
    flagged = scored[:k]

    # group flagged claims by org
    by_org: dict[str, list[tuple[float, dict]]] = {}
    for s, c in flagged:
        by_org.setdefault(c.get("org_id", "?"), []).append((s, c))

    leads: list[Lead] = []
    for org, items in by_org.items():
        items.sort(key=lambda t: t[0], reverse=True)
        avg_score = sum(s for s, _ in items) / len(items)
        risk = round(min(100.0, avg_score * 100), 1)
        org_name = items[0][1].get("org_name", org)
        top = items[0][1]
        leads.append(Lead(
            id=f"LEAD-IFOREST-{org}",
            module="anomaly",
            lead_type="novel_pattern",
            org_id=org, org_name=org_name,
            drug=top.get("drug_name"),
            risk_score=risk,
            severity=severity_from_score(risk),
            description=(
                f"「{org_name}」{len(items)} 笔结算被孤立森林判为高维异常"
                f"（平均异常分 {avg_score:.2f}），疑为未归类的新型套保模式，"
                "建议人工确认后沉淀为监控规则。"
            ),
            evidence=[LeadEvidence(
                kind="ml", metrics={
                    "method": "isolation_forest",
                    "flagged_claims": len(items),
                    "avg_anomaly_score": round(avg_score, 3),
                    "max_anomaly_score": round(items[0][0], 3),
                    "features": ["drug_cost", "total_cost", "insurance_paid",
                                 "los_days", "daily_cost", "drg_weight",
                                 "inpatient", "readmit", "aux_drug"],
                },
                description="孤立森林多维异常评分（无监督）",
            )],
            related_claims=[c["claim_id"] for _, c in items][:30],
            suggested_action="稽核员确认后调用 POST /regulation/rules/promote 沉淀为规则",
            detected_at="",
        ))
    return sorted(leads, key=lambda l: l.risk_score, reverse=True)
