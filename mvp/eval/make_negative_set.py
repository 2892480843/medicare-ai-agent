"""Generate a 100-case NEGATIVE set (genuinely-compliant prescriptions).

Why: the 黄金集 has only 10 compliant cases, so 误报率/特异度 measured on it is
statistically fragile. This builds 100 true-negative prescriptions from a curated
list of unambiguously **on-label, first-line, standard-dose** regimens, each paired
with **normal-lab adult** demographics (no special population, no renal/hepatic
impairment, no co-medication → no contraindication/interaction). Every case is
constructed to be compliant, so ANY violation an auditor returns is a genuine
false positive. Output mirrors the golden-set CSV schema (load_cases reads it).

Usage:
    cd mvp && .venv/bin/python -m eval.make_negative_set
    -> writes ../测试数据/阴性集_100张合规处方.csv  (NEG-001 .. NEG-100)
"""
from __future__ import annotations

import csv
from pathlib import Path

# (drug, dose, freq, route, duration_days, icd10, dx_text, note)
# Each is a textbook on-label first-line regimen at a standard dose.
REGIMENS = [
    ("阿莫西林胶囊", "0.5g", "tid", "po", 7, "J03.9", "急性化脓性扁桃体炎", "青霉素类一线，细菌指征明确"),
    ("二甲双胍片", "0.5g", "tid", "po", 30, "E11.9", "2型糖尿病", "T2DM 一线，肾功正常"),
    ("氨氯地平片", "5mg", "qd", "po", 30, "I10", "原发性高血压", "CCB 一线降压"),
    ("奥美拉唑肠溶胶囊", "20mg", "qd", "po", 14, "K21.0", "胃食管反流病", "PPI 标准剂量"),
    ("阿托伐他汀钙片", "20mg", "qn", "po", 30, "E78.5", "高脂血症", "他汀标准剂量"),
    ("氯雷他定片", "10mg", "qd", "po", 7, "J30.1", "变应性鼻炎", "二代抗组胺一线"),
    ("对乙酰氨基酚片", "0.5g", "tid", "po", 3, "R50.9", "发热", "退热，日剂量<2g 安全"),
    ("缬沙坦胶囊", "80mg", "qd", "po", 30, "I10", "原发性高血压", "ARB 一线降压"),
    ("琥珀酸美托洛尔缓释片", "47.5mg", "qd", "po", 30, "I20.9", "稳定型心绞痛", "β阻滞剂抗心绞痛一线"),
    ("阿司匹林肠溶片", "100mg", "qd", "po", 30, "I25.1", "冠状动脉粥样硬化性心脏病", "冠心病二级预防"),
    ("孟鲁司特钠片", "10mg", "qn", "po", 30, "J45.901", "支气管哮喘", "白三烯受体拮抗剂"),
    ("甲钴胺片", "0.5mg", "tid", "po", 30, "G62.9", "周围神经病变", "营养神经标准剂量"),
    ("碳酸钙D3片", "1片", "qd", "po", 30, "M81.9", "骨质疏松症", "钙剂补充"),
    ("左甲状腺素钠片", "50ug", "qd", "po", 30, "E03.9", "甲状腺功能减退症", "替代治疗起始剂量"),
    ("厄贝沙坦片", "150mg", "qd", "po", 30, "I10", "原发性高血压", "ARB 一线降压"),
    ("瑞舒伐他汀钙片", "10mg", "qn", "po", 30, "E78.5", "高脂血症", "他汀标准剂量"),
    ("头孢呋辛酯片", "0.25g", "bid", "po", 7, "J01.900", "急性鼻窦炎", "二代头孢，细菌性鼻窦炎"),
    ("蒙脱石散", "3g", "tid", "po", 3, "A09.900", "感染性腹泻", "肠黏膜保护剂"),
    ("多潘立酮片", "10mg", "tid", "po", 7, "K30", "功能性消化不良", "促胃肠动力标准剂量"),
    ("呋喃妥因肠溶片", "0.1g", "tid", "po", 5, "N30.000", "急性膀胱炎", "非复杂性膀胱炎一线"),
    ("雷贝拉唑钠肠溶片", "20mg", "qd", "po", 28, "K25.900", "胃溃疡", "PPI 标准疗程"),
    ("氢氯噻嗪片", "25mg", "qd", "po", 30, "I10", "原发性高血压", "噻嗪利尿剂一线"),
    ("格列美脲片", "2mg", "qd", "po", 30, "E11.9", "2型糖尿病", "磺脲类，肾功正常"),
    ("布洛芬缓释胶囊", "0.3g", "bid", "po", 5, "M25.561", "膝关节痛", "NSAID 短疗程"),
    ("枸橼酸铋钾颗粒", "1袋", "qid", "po", 14, "K29.500", "慢性胃炎", "胃黏膜保护"),
]

# Normal-lab adult profiles — no special population, no renal/hepatic impairment.
# (age, gender, cr_umol_l, egfr, alt)
PROFILES = [
    (35, "F", 62, 98, 22),
    (52, "M", 80, 88, 28),
    (28, "F", 56, 106, 18),
    (60, "M", 84, 82, 31),
]

HEADER = [
    "case_id", "expected_outcome", "expected_violation_type", "expected_severity",
    "patient_age", "patient_gender", "patient_special",
    "patient_cr_umol_l", "patient_egfr", "patient_alt",
    "diagnosis_icd10", "diagnosis_text",
    "drug_name", "drug_dose", "drug_freq", "drug_route", "drug_duration_days",
    "co_medications", "expected_evidence_sources", "notes",
]


def build_rows() -> list[list]:
    rows: list[list] = []
    i = 0
    # 25 regimens × 4 profiles = 100 deterministic true-negative cases
    for prof in PROFILES:
        age, gender, cr, egfr, alt = prof
        for reg in REGIMENS:
            i += 1
            drug, dose, freq, route, dur, icd10, dx, note = reg
            rows.append([
                f"NEG-{i:03d}", "compliant", "none", "none",
                age, gender, "none",
                cr, egfr, alt,
                icd10, dx,
                drug, dose, freq, route, dur,
                "none", "", f"合规真阴性：{note}",
            ])
    return rows


def main():
    out = Path(__file__).resolve().parent.parent.parent / "测试数据" / "阴性集_100张合规处方.csv"
    rows = build_rows()
    with open(out, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(HEADER)
        w.writerows(rows)
    print(f"wrote {len(rows)} compliant cases -> {out}")


if __name__ == "__main__":
    main()
