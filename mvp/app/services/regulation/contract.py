"""Detector contract + registry + config-driven rules (演进方案 §3.5 / P4).

Goal: 「新增检测规则 = 新增一个 Detector 类 + 注册」, and 「F12 规则自进化 =
DB 里增一条规则记录」.

- ``DetectionContext`` gives detectors typed, store-agnostic access to claims
  (grouping helpers + merged config), so they don't reach into raw dict layout.
- ``Detector`` is the uniform contract; the 5 existing detectors are wrapped as
  adapters, so their logic is untouched.
- ``ConfigRuleDetector`` reads threshold rules from config (YAML defaults + DB
  ``promoted_rules``) — adding a rule is data, not code (F12).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Protocol
from uuid import uuid4

from app.core.logger import logger
from app.models.settlement import Lead, LeadEvidence
from app.services.regulation.anomaly import discover_novel_anomalies
from app.services.regulation.dip_auditor import audit_dip
from app.services.regulation.drg_auditor import audit_drg
from app.services.regulation.fraud_detector import detect_fraud
from app.services.regulation.iforest import detect_iforest_anomalies
from app.services.regulation.lead_miner import mine_leads


@dataclass
class DetectionContext:
    """Typed, store-agnostic view of the claims under analysis + config."""

    claims: list[dict]
    config: dict = field(default_factory=dict)
    _by_org: dict[str, list[dict]] | None = None
    _by_doctor: dict[str, list[dict]] | None = None

    def cfg(self, key: str, default=None):
        return self.config.get(key, default)

    def by_org(self) -> dict[str, list[dict]]:
        if self._by_org is None:
            grouped: dict[str, list[dict]] = {}
            for c in self.claims:
                grouped.setdefault(c.get("org_id", "?"), []).append(c)
            self._by_org = grouped
        return self._by_org

    def by_doctor(self) -> dict[str, list[dict]]:
        if self._by_doctor is None:
            grouped: dict[str, list[dict]] = {}
            for c in self.claims:
                grouped.setdefault(c.get("doctor_id", "?"), []).append(c)
            self._by_doctor = grouped
        return self._by_doctor


class Detector(Protocol):
    name: str

    def detect(self, ctx: DetectionContext) -> list[Lead]: ...


class _FnDetector:
    """Adapter wrapping an existing ``fn(claims, **kw) -> list[Lead]``."""

    def __init__(self, name: str, fn: Callable[..., list[Lead]], **kwargs) -> None:
        self.name = name
        self._fn = fn
        self._kwargs = kwargs

    def detect(self, ctx: DetectionContext) -> list[Lead]:
        return self._fn(ctx.claims, **self._kwargs)


_OPS = {
    "gt": lambda a, b: a > b,
    "ge": lambda a, b: a >= b,
    "lt": lambda a, b: a < b,
    "le": lambda a, b: a <= b,
    "eq": lambda a, b: a == b,
}


class ConfigRuleDetector:
    """Emit leads from declarative threshold rules (config / DB).

    A rule: {id, lead_type, field, op, threshold, severity, description,
             filters?: {field: value}}. F12 self-evolution = appending a rule row.
    """

    name = "config_rules"

    def detect(self, ctx: DetectionContext) -> list[Lead]:
        rules = ctx.cfg("rules", []) or []
        leads: list[Lead] = []
        for rule in rules:
            op = _OPS.get(rule.get("op", ""))
            fieldname, thr = rule.get("field"), rule.get("threshold")
            if not op or not fieldname:
                continue
            filters = rule.get("filters", {}) or {}
            by_org: dict[str, list[dict]] = {}
            for c in ctx.claims:
                if any(c.get(k) != v for k, v in filters.items()):
                    continue
                val = c.get(fieldname)
                if not isinstance(val, (int, float)):
                    continue
                if op(val, thr):
                    by_org.setdefault(c.get("org_id", "?"), []).append(c)
            for org_id, matched in by_org.items():
                leads.append(self._lead(rule, org_id, matched))
        return leads

    @staticmethod
    def _lead(rule: dict, org_id: str, matched: list[dict]) -> Lead:
        first = matched[0]
        desc = rule.get("description", rule.get("lead_type", "rule"))
        desc = desc.replace("{threshold}", str(rule.get("threshold")))
        score = min(95.0, 50.0 + 8.0 * len(matched))
        return Lead(
            id=uuid4().hex[:12],
            module="anomaly",  # generic bucket for config rules
            lead_type=rule.get("lead_type", "config_rule"),
            org_id=org_id,
            org_name=first.get("org_name"),
            risk_score=score,
            severity=rule.get("severity", "medium"),
            description=f"{desc}（命中 {len(matched)} 笔）",
            evidence=[LeadEvidence(
                kind="rule",
                description=f"{rule.get('field')} {rule.get('op')} {rule.get('threshold')}",
                metrics={"matched": len(matched), "rule_id": rule.get("id")},
            )],
            related_claims=[c.get("claim_id") for c in matched if c.get("claim_id")][:50],
            suggested_action="按配置规则下钻核查",
        )


class DetectorRegistry:
    def __init__(self) -> None:
        self._dets: list[Detector] = []

    def register(self, d: Detector) -> Detector:
        self._dets.append(d)
        return d

    @property
    def names(self) -> list[str]:
        return [d.name for d in self._dets]

    def run(self, ctx: DetectionContext) -> list[Lead]:
        out: list[Lead] = []
        for d in self._dets:
            try:
                found = d.detect(ctx)
                out.extend(found)
                logger.debug(f"[detector:{d.name}] {len(found)} leads")
            except Exception as e:  # one detector must not break the sweep
                logger.error(f"[detector:{d.name}] failed: {e}")
        return out


# Default thresholds + rules (YAML-equivalent; F12 rules are appended from DB).
DEFAULT_CONFIG: dict = {
    "iforest_contamination": 0.15,
    "rules": [
        {
            "id": "R-op-highcost",
            "lead_type": "outpatient_cost_outlier",
            "filters": {"visit_type": "outpatient"},
            "field": "total_cost_cny", "op": "gt", "threshold": 3000,
            "severity": "medium",
            "description": "门诊单笔总费用畸高(>¥{threshold})",
        },
    ],
}


def build_default_registry() -> DetectorRegistry:
    reg = DetectorRegistry()
    reg.register(_FnDetector("lead_miner", mine_leads))
    reg.register(_FnDetector("fraud_detector", detect_fraud))
    reg.register(_FnDetector("drg_auditor", audit_drg))
    reg.register(_FnDetector("dip_auditor", audit_dip))
    reg.register(_FnDetector("anomaly", discover_novel_anomalies))
    reg.register(_FnDetector(
        "iforest", detect_iforest_anomalies,
        contamination=DEFAULT_CONFIG["iforest_contamination"],
    ))
    reg.register(ConfigRuleDetector())
    return reg


default_registry = build_default_registry()


async def load_config() -> dict:
    """Default config + structured DB ``promoted_rules`` (F12)."""
    from app.services.storage.store import get_store

    config = {**DEFAULT_CONFIG, "rules": list(DEFAULT_CONFIG["rules"])}
    try:
        promoted = await get_store().list_promoted_rules(limit=200)
    except Exception:
        promoted = []
    for p in promoted:
        if p.get("field") and p.get("op") and p.get("lead_type"):
            config["rules"].append(p)
    return config


async def run_detectors(
    claims: list[dict], registry: DetectorRegistry | None = None
) -> list[Lead]:
    """Run every registered detector over the claims with merged config."""
    config = await load_config()
    ctx = DetectionContext(claims=claims, config=config)
    return (registry or default_registry).run(ctx)
