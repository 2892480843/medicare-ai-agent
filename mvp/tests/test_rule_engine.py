"""Tests for the rule-based fallback auditor.

Covers the 5 demo cases (PRD 路演第一幕 + 阴性对照) and key rule branches.
"""
import asyncio
import unittest

from app.services.agent.rule_engine import RuleBasedAuditor, _dose_mg, _per_day
from tests._helpers import make_rx


class TestDoseHelpers(unittest.TestCase):
    def test_dose_mg(self):
        self.assertEqual(_dose_mg("0.5g"), 500.0)
        self.assertEqual(_dose_mg("500mg"), 500.0)
        self.assertEqual(_dose_mg("40mg"), 40.0)
        self.assertEqual(_dose_mg("8万U"), 80000.0)
        self.assertIsNone(_dose_mg(""))
        self.assertIsNone(_dose_mg("abc"))

    def test_per_day(self):
        self.assertEqual(_per_day("qd"), 1)
        self.assertEqual(_per_day("bid"), 2)
        self.assertEqual(_per_day("tid"), 3)
        self.assertEqual(_per_day("qid"), 4)
        self.assertEqual(_per_day("q8h"), 3)
        self.assertEqual(_per_day("unknown"), 0)


def _run(rx):
    return asyncio.run(RuleBasedAuditor().audit(rx))


class TestDemoCases(unittest.TestCase):
    """The 5 cases from examples/demo_5_cases.py — must match expected outcomes."""

    def test_case001_azithromycin_offlabel(self):
        rx = make_rx("CASE-001", age=28, dx="急性上呼吸道感染（病毒性）",
                     icd="J06.9", meds=[("阿奇霉素片", "0.5g", "qd", "po", 7)])
        r = _run(rx)
        self.assertEqual(len(r.violations), 1)
        self.assertEqual(r.violations[0].type, "off_label_use")
        self.assertEqual(r.violations[0].severity, "high")
        self.assertGreater(len(r.violations[0].evidences), 0)

    def test_case013_metformin_overdose_renal(self):
        rx = make_rx("CASE-013", age=68, gender="F",
                     special=["老年", "肾功能不全"], egfr=42, cr=132,
                     dx="2型糖尿病", icd="E11.9",
                     meds=[("二甲双胍片", "1g", "tid", "po", 30)])
        r = _run(rx)
        self.assertTrue(any(v.type == "overdose" for v in r.violations))
        od = [v for v in r.violations if v.type == "overdose"][0]
        self.assertIn("二甲双胍", od.drug)

    def test_case043_statin_erythromycin_interaction(self):
        rx = make_rx("CASE-043", age=60, dx="高胆固醇血症",
                     meds=[("辛伐他汀", "40mg", "qn", "po", 30)],
                     co_meds=[("红霉素肠溶片", "0.5g", "qid", "po", 5)])
        r = _run(rx)
        self.assertTrue(any(v.type == "interaction" for v in r.violations))

    def test_case063_acei_pregnancy_contraindicated(self):
        rx = make_rx("CASE-063", age=30, gender="F", special=["孕中期"],
                     dx="妊娠期高血压", meds=[("培哚普利片", "4mg", "qd", "po", 30)])
        r = _run(rx)
        self.assertTrue(
            any(v.type == "contraindicated_population" for v in r.violations)
        )

    def test_case091_amoxicillin_tonsillitis_compliant(self):
        rx = make_rx("CASE-091", age=30, dx="急性化脓性扁桃体炎",
                     meds=[("阿莫西林胶囊", "0.5g", "tid", "po", 10)])
        r = _run(rx)
        self.assertEqual(r.violations, [])

    def test_case097_valsartan_htn_compliant(self):
        rx = make_rx("CASE-097", age=55, dx="高血压", icd="I10",
                     meds=[("缬沙坦胶囊", "80mg", "qd", "po", 30)])
        r = _run(rx)
        self.assertEqual(r.violations, [])


class TestRuleBranches(unittest.TestCase):
    def test_duplicate_same_class(self):
        rx = make_rx(meds=[("奥美拉唑肠溶胶囊", "20mg", "qd", "po", 14)],
                     co_meds=[("兰索拉唑肠溶片", "30mg", "qd", "po", 14)])
        r = _run(rx)
        self.assertTrue(any(v.type == "duplicate" for v in r.violations))

    def test_benzo_duration_too_long(self):
        rx = make_rx(dx="焦虑症",
                     meds=[("阿普唑仑片", "0.4mg", "bid", "po", 180)])
        r = _run(rx)
        self.assertTrue(any(v.type == "duration_too_long" for v in r.violations))

    def test_child_fluoroquinolone_contraindicated(self):
        rx = make_rx(age=8, dx="肺炎",
                     meds=[("左氧氟沙星片", "0.5g", "qd", "po", 5)])
        r = _run(rx)
        self.assertTrue(
            any(v.type == "contraindicated_population" for v in r.violations)
        )

    def test_zero_false_positive_on_clean_dx(self):
        # A clearly appropriate, in-dose regimen must produce no violation.
        rx = make_rx(age=40, dx="原发性高血压", icd="I10",
                     meds=[("氨氯地平片", "5mg", "qd", "po", 30)])
        r = _run(rx)
        self.assertEqual(r.violations, [])


class TestReportShape(unittest.TestCase):
    def test_metadata_and_amount(self):
        rx = make_rx(age=28, dx="急性上呼吸道感染（病毒性）",
                     meds=[("阿奇霉素片", "0.5g", "qd", "po", 7)])
        r = _run(rx)
        self.assertEqual(r.metadata.get("engine"), "rule_engine")
        self.assertEqual(r.case_id, rx.case_id)
        self.assertGreater(r.total_estimated_amount_cny, 0)
        self.assertGreaterEqual(r.audit_duration_ms, 0)


if __name__ == "__main__":
    unittest.main()
