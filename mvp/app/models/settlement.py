"""Data models for the regulation layer (F9-F14).

These extend the prescription/audit domain with settlement-, organization-,
and risk-level objects needed for fraud detection, DRG auditing and fund-risk
surveillance. All detection modules emit `Lead` / `RiskFlag` records.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

# ---- Settlement (a paid insurance claim, derived from a prescription) ----

VisitType = Literal["outpatient", "inpatient"]
FraudTag = Literal[
    "none",
    "swap_high_value_drug",   # 串换高价药
    "inflated_frequency",     # 虚记/多记费用
    "split_hospitalization",  # 分解住院
    "bed_renting",            # 挂床住院
    "referral_kickback",      # 转诊回流
    "drg_upcoding",           # DRG 高编
    "low_bar_admission",      # 低标入院
]


class Settlement(BaseModel):
    """A settled insurance claim record (one prescription/visit)."""
    claim_id: str
    case_id: str                       # links back to golden prescription
    org_id: str                        # 医疗机构ID
    org_name: str
    department: str                    # 科室
    doctor_id: str
    doctor_name: str
    visit_type: VisitType
    visit_date: str                    # ISO date
    diagnosis_icd10: str
    diagnosis_text: str
    drug_name: str
    drug_total_cost_cny: float         # 药品费用
    total_cost_cny: float              # 总费用
    insurance_paid_cny: float          # 医保支付
    # inpatient-only
    drg_code: str | None = None        # DRG 组编码（住院）
    drg_weight: float | None = None    # DRG 权重/CMI
    dip_score: float | None = None     # DIP 病种分值（点数，住院）
    dip_payment_cny: float | None = None  # DIP 应付 = 分值 × 分值单价
    los_days: int | None = None        # 住院天数 length of stay
    readmit_within_15d: bool = False   # 15天内再入院（分解住院信号）
    # ground truth for evaluation (synthetic data only)
    fraud_tag: FraudTag = "none"


class LeadEvidence(BaseModel):
    kind: str                          # e.g. "stat", "rule", "knows"
    description: str
    metrics: dict = Field(default_factory=dict)


class Lead(BaseModel):
    """A mined violation lead (F9) — a suspicious cluster worth investigating."""
    id: str
    module: Literal["lead_miner", "fraud_detector", "drg_auditor", "dip_auditor", "anomaly"]
    lead_type: str                     # e.g. drug_dx_anomaly, split_hospitalization
    org_id: str | None = None
    org_name: str | None = None
    doctor_id: str | None = None
    doctor_name: str | None = None
    drug: str | None = None
    risk_score: float                  # 0-100
    severity: Literal["high", "medium", "low"] = "medium"
    description: str
    evidence: list[LeadEvidence] = Field(default_factory=list)
    related_claims: list[str] = Field(default_factory=list)  # claim_ids
    suggested_action: str = "建议下钻核查相关结算明细"
    detected_at: str = ""


class RiskFlag(BaseModel):
    """A risk indicator on an organization / fund dimension (F13)."""
    id: str
    dimension: Literal["fund_solvent", "spend_surge", "org_risk",
                       "drg_spend", "region_risk"]
    target_id: str                     # org_id or "fund"
    target_name: str
    level: Literal["red", "yellow", "blue"]  # 红/黄/蓝牌
    risk_score: float                  # 0-100
    metric_name: str
    metric_value: float
    threshold: float
    description: str
    detected_at: str = ""
