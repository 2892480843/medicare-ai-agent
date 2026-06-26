"""Import real / desensitized settlement claims from CSV into the regulation layer.

Replaces the synthetic `generate_settlements()` data so 线索挖掘 / 欺诈筛查 /
DRG·DIP 监管 / 风险研判 run on **real** claims. Tolerant to common Chinese column
aliases (real HIS/医保结算导出表头千差万别); rows that fail validation are skipped
and reported, never aborting the whole import.

Required after mapping: claim_id, org_id, total_cost_cny. Everything else is
defaulted (department/doctor/diagnosis…) so a sparse real export still loads.
"""
from __future__ import annotations

import csv
import io

from app.core.logger import logger
from app.models.settlement import Settlement

# canonical Settlement field → accepted column headers (English + 常见中文别名)
_ALIASES: dict[str, list[str]] = {
    "claim_id": ["claim_id", "结算单号", "结算id", "单据号", "费用单号", "结算流水号"],
    "case_id": ["case_id", "病例号", "就诊流水号", "处方号", "就诊id"],
    "org_id": ["org_id", "机构编码", "机构id", "定点机构编码", "医疗机构编码"],
    "org_name": ["org_name", "机构名称", "医院名称", "定点机构名称", "医疗机构名称"],
    "department": ["department", "科室", "就诊科室", "开单科室"],
    "doctor_id": ["doctor_id", "医生编码", "医师编码", "医生id", "医师id"],
    "doctor_name": ["doctor_name", "医生姓名", "医师姓名", "开单医师"],
    "visit_type": ["visit_type", "就诊类型", "门诊住院标志", "门急诊住院类别"],
    "visit_date": ["visit_date", "就诊日期", "结算日期", "费用发生日期", "出院日期"],
    "diagnosis_icd10": ["diagnosis_icd10", "诊断编码", "主诊断icd", "icd10", "疾病编码"],
    "diagnosis_text": ["diagnosis_text", "诊断名称", "主诊断", "疾病名称"],
    "drug_name": ["drug_name", "药品名称", "项目名称", "主要药品"],
    "drug_total_cost_cny": ["drug_total_cost_cny", "药品费用", "药费", "西药费"],
    "total_cost_cny": ["total_cost_cny", "总费用", "费用合计", "医疗总费用", "医疗费总额"],
    "insurance_paid_cny": ["insurance_paid_cny", "医保支付", "统筹支付", "基金支付", "统筹基金支付"],
    "drg_code": ["drg_code", "drg编码", "drg组", "drg组编码"],
    "drg_weight": ["drg_weight", "drg权重", "权重", "cmi"],
    "dip_score": ["dip_score", "病种分值", "dip分值", "分值"],
    "dip_payment_cny": ["dip_payment_cny", "分值应付", "dip应付", "分值结算金额"],
    "los_days": ["los_days", "住院天数", "住院日", "实际住院天数"],
    "readmit_within_15d": ["readmit_within_15d", "15天再入院", "再入院标志"],
    "fraud_tag": ["fraud_tag", "欺诈标记", "标签"],
}

_VISIT_MAP = {
    "inpatient": "inpatient", "住院": "inpatient", "1": "inpatient", "i": "inpatient", "zy": "inpatient",
    "outpatient": "outpatient", "门诊": "outpatient", "门急诊": "outpatient",
    "0": "outpatient", "o": "outpatient", "mz": "outpatient",
}
_NUMERIC = ("drug_total_cost_cny", "total_cost_cny", "insurance_paid_cny",
            "drg_weight", "dip_score", "dip_payment_cny")
_TRUE = {"1", "true", "是", "y", "yes"}


def _reverse_map(headers: list[str]) -> dict[str, str]:
    """header(原样) → canonical field, matched case-insensitively on a trimmed alias."""
    rev: dict[str, str] = {}
    for h in headers:
        key = (h or "").strip().lower()
        for field, names in _ALIASES.items():
            if key in names:
                rev[h] = field
                break
    return rev


def build_settlement(rec: dict, fallback_id: str) -> tuple[dict | None, str | None]:
    """Coerce one partial settlement dict (a CSV row **or** a manually-entered
    record) into a validated Settlement dict.

    ``total_cost_cny`` is the only hard requirement; every other field is
    type-normalized then defaulted, so a sparse real export — or a quick manual
    entry with just 机构 + 总费用 — still loads. Returns ``(record, None)`` on
    success or ``(None, error)`` when Settlement validation fails.
    """
    # drop empty cells so .setdefault() fills them (handles str / number / None alike)
    rec = {k: v for k, v in rec.items() if v is not None and str(v).strip() != ""}

    if "visit_type" in rec:
        rec["visit_type"] = _VISIT_MAP.get(str(rec["visit_type"]).strip().lower(), "outpatient")
    for nf in _NUMERIC:
        if nf in rec:
            try:
                rec[nf] = float(str(rec[nf]).replace(",", ""))
            except (ValueError, TypeError):
                rec.pop(nf)
    if "los_days" in rec:
        try:
            rec["los_days"] = int(float(rec["los_days"]))
        except (ValueError, TypeError):
            rec.pop("los_days")
    if "readmit_within_15d" in rec and not isinstance(rec["readmit_within_15d"], bool):
        rec["readmit_within_15d"] = str(rec["readmit_within_15d"]).strip().lower() in _TRUE

    # light defaults so a sparse record still loads (total_cost is the only hard requirement)
    rec.setdefault("claim_id", fallback_id)
    rec.setdefault("case_id", rec["claim_id"])
    rec.setdefault("org_id", "UNKNOWN")
    rec.setdefault("org_name", rec.get("org_id", ""))
    rec.setdefault("department", "")
    rec.setdefault("doctor_id", "UNKNOWN")
    rec.setdefault("doctor_name", "")
    rec.setdefault("visit_type", "outpatient")
    rec.setdefault("visit_date", "")
    rec.setdefault("diagnosis_icd10", "R69")
    rec.setdefault("diagnosis_text", "")
    rec.setdefault("drug_name", "")
    rec.setdefault("drug_total_cost_cny", rec.get("total_cost_cny", 0.0))
    rec.setdefault("insurance_paid_cny", rec.get("total_cost_cny", 0.0))
    rec.setdefault("fraud_tag", "none")

    try:
        return Settlement(**rec).model_dump(), None
    except Exception as e:  # validation error → skip + report, don't abort
        return None, str(e)[:120]


def parse_settlements_csv(text: str) -> tuple[list[dict], list[str]]:
    """Parse a settlement CSV → (validated Settlement dicts, per-row error messages)."""
    reader = csv.DictReader(io.StringIO(text))
    rev = _reverse_map(reader.fieldnames or [])
    if "total_cost_cny" not in rev.values():
        return [], ["未识别到「总费用」列；请确保表头含 total_cost_cny 或「总费用/费用合计」"]

    out: list[dict] = []
    errors: list[str] = []
    for i, row in enumerate(reader, start=2):  # row 1 = header
        rec: dict = {}
        for h, v in row.items():
            f = rev.get(h)
            if f and v is not None and str(v).strip() != "":
                rec[f] = str(v).strip()
        built, err = build_settlement(rec, f"IMP-{i:06d}")
        if err:
            errors.append(f"行{i}: {err}")
        else:
            out.append(built)
    logger.info(f"[importer] parsed {len(out)} settlements, {len(errors)} skipped")
    return out, errors


def build_settlements_from_records(records: list[dict]) -> tuple[list[dict], list[str]]:
    """Manual-entry path: coerce a list of partial settlement dicts (one per form
    submission) into validated Settlements, reusing the same defaulting as CSV.

    At least 总费用 must be present on each row; the rest is defaulted. Invalid
    rows are skipped and reported (1-based index) instead of aborting the batch.
    """
    out: list[dict] = []
    errors: list[str] = []
    for i, rec in enumerate(records, start=1):
        if not isinstance(rec, dict):
            errors.append(f"第{i}条: 记录格式应为对象")
            continue
        built, err = build_settlement(dict(rec), f"MAN-{i:06d}")
        if err:
            errors.append(f"第{i}条: {err}")
        else:
            out.append(built)
    logger.info(f"[importer] manual-built {len(out)} settlements, {len(errors)} skipped")
    return out, errors
