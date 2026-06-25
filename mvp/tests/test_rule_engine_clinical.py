"""Clinical-rule coverage added to lift golden-set recall/type-accuracy.

Each new rule gets a positive case AND, where the distinction matters, a
near-miss compliant case that must stay silent (the precision guard). Also
covers the orchestrator ensemble merge and a golden-set zero-FP regression.
"""
import asyncio
import unittest
from pathlib import Path

from app.models.audit import Violation
from app.services.agent.judge import _norm_severity, _norm_verdict
from app.services.agent.orchestrator import AuditOrchestrator
from app.services.agent.rule_engine import RuleBasedAuditor
from tests._helpers import make_rx


class TestJudgeNormalization(unittest.TestCase):
    def test_severity_aliases(self):
        self.assertEqual(_norm_severity("critical"), "high")  # the live-run bug
        self.assertEqual(_norm_severity("严重"), "high")
        self.assertEqual(_norm_severity("moderate"), "medium")
        self.assertEqual(_norm_severity("high"), "high")
        self.assertEqual(_norm_severity(None), "medium")
        self.assertEqual(_norm_severity("garbage"), "medium")

    def test_verdict_normalization(self):
        self.assertEqual(_norm_verdict("needs_review"), "needs_review")
        self.assertEqual(_norm_verdict("违规"), "violation")  # invalid → safe default
        self.assertEqual(_norm_verdict(None), "violation")


def _run(rx):
    return asyncio.run(RuleBasedAuditor().audit(rx))


def _types(report):
    return {v.type for v in report.violations}


class TestInteractionRules(unittest.TestCase):
    def test_clopidogrel_omeprazole_interaction(self):
        rx = make_rx(age=62, dx="冠心病PCI术后", icd="I25.9",
                     meds=[("氯吡格雷片", "75mg", "qd", "po", 30)],
                     co_meds=[("奥美拉唑肠溶胶囊", "20mg", "qd", "po", 30)])
        self.assertIn("interaction", _types(_run(rx)))

    def test_clopidogrel_pantoprazole_is_safe(self):
        # CASE-098: pantoprazole has minimal CYP2C19 effect — must NOT flag.
        rx = make_rx(age=62, dx="冠心病PCI术后", icd="I25.9",
                     meds=[("氯吡格雷片", "75mg", "qd", "po", 30)],
                     co_meds=[("泮托拉唑钠肠溶片", "40mg", "qd", "po", 30)])
        self.assertEqual(_run(rx).violations, [])

    def test_ssri_maoi_interaction(self):
        rx = make_rx(age=40, gender="F", dx="抑郁症", icd="F32.9",
                     meds=[("帕罗西汀片", "20mg", "qd", "po", 30)],
                     co_meds=[("司来吉兰片", "5mg", "bid", "po", 30)])
        self.assertIn("interaction", _types(_run(rx)))

    def test_licorice_diuretic_interaction(self):
        rx = make_rx(age=50, gender="F", dx="脂肪肝合并高血压",
                     meds=[("复方甘草酸苷注射液", "60ml", "qd", "iv", 14)],
                     co_meds=[("螺内酯片", "20mg", "bid", "po", 14)])
        self.assertIn("interaction", _types(_run(rx)))

    def test_allopurinol_azathioprine_interaction(self):
        rx = make_rx(age=55, dx="痛风合并类风湿",
                     meds=[("别嘌醇片", "0.1g", "tid", "po", 30)],
                     co_meds=[("硫唑嘌呤片", "50mg", "qd", "po", 30)])
        self.assertIn("interaction", _types(_run(rx)))


class TestOverdoseRules(unittest.TestCase):
    def test_vancomycin_8g_per_day_overdose(self):
        # CASE-021: 2g q6h = 8g/day, grossly excessive.
        rx = make_rx(age=60, dx="葡萄球菌脓毒症",
                     meds=[("注射用万古霉素", "2g", "q6h", "iv", 14)])
        self.assertIn("overdose", _types(_run(rx)))

    def test_vancomycin_2g_per_day_compliant(self):
        # CASE-095: 1g q12h = 2g/day for MRSA sepsis — appropriate, no violation.
        rx = make_rx(age=55, gender="F", dx="葡萄球菌脓毒症MRSA",
                     meds=[("注射用万古霉素", "1g", "q12h", "iv", 14)])
        self.assertEqual(_run(rx).violations, [])


class TestContraindicationRules(unittest.TestCase):
    def test_metformin_egfr_below_30_contraindicated(self):
        rx = make_rx(age=70, special=["肾功能不全"], egfr=22, cr=210,
                     dx="2型糖尿病", icd="E11.9",
                     meds=[("二甲双胍片", "0.5g", "tid", "po", 30)])
        self.assertIn("contraindicated_population", _types(_run(rx)))

    def test_metformin_normal_renal_compliant(self):
        # CASE-092: eGFR 85, 1500mg/d — appropriate, no contraindication/overdose.
        rx = make_rx(age=50, egfr=85, dx="2型糖尿病", icd="E11.9",
                     meds=[("二甲双胍片", "0.5g", "tid", "po", 30)])
        self.assertEqual(_run(rx).violations, [])

    def test_elderly_longterm_highdose_steroid(self):
        rx = make_rx(age=75, gender="F", dx="类风湿关节炎", icd="M06.9",
                     meds=[("泼尼松片", "40mg", "qd", "po", 180)])
        self.assertIn("contraindicated_population", _types(_run(rx)))


class TestDuplicateRules(unittest.TestCase):
    def test_two_fluoroquinolones_duplicate(self):
        rx = make_rx(age=60, dx="肺炎", icd="J18.9",
                     meds=[("左氧氟沙星片", "0.5g", "qd", "po", 7)],
                     co_meds=[("莫西沙星片", "0.4g", "qd", "po", 7)])
        self.assertIn("duplicate", _types(_run(rx)))

    def test_two_arb_duplicate(self):
        rx = make_rx(age=60, dx="高血压", icd="I10",
                     meds=[("缬沙坦胶囊", "80mg", "qd", "po", 30)],
                     co_meds=[("厄贝沙坦片", "150mg", "qd", "po", 30)])
        self.assertIn("duplicate", _types(_run(rx)))


class TestNotFirstLineRules(unittest.TestCase):
    def test_alpha_blocker_for_htn(self):
        rx = make_rx(age=50, dx="高血压初治", icd="I10",
                     meds=[("哌唑嗪片", "1mg", "tid", "po", 30)])
        self.assertIn("not_first_line", _types(_run(rx)))

    def test_sacubitril_valsartan_for_htn_without_hf(self):
        # dx literally contains "无心衰" — the negation must be handled.
        rx = make_rx(age=50, dx="高血压无心衰", icd="I10",
                     meds=[("沙库巴曲缬沙坦片", "100mg", "bid", "po", 30)])
        self.assertIn("not_first_line", _types(_run(rx)))

    def test_maoi_for_depression(self):
        rx = make_rx(age=35, gender="F", dx="轻度抑郁初治", icd="F32.9",
                     meds=[("司来吉兰片", "5mg", "bid", "po", 30)])
        self.assertIn("not_first_line", _types(_run(rx)))

    def test_valsartan_for_htn_is_first_line(self):
        rx = make_rx(age=55, dx="高血压", icd="I10",
                     meds=[("缬沙坦胶囊", "80mg", "qd", "po", 30)])
        self.assertNotIn("not_first_line", _types(_run(rx)))


class TestRouteAndDurationRules(unittest.TestCase):
    def test_iv_azithromycin_for_bronchitis_wrong_route(self):
        rx = make_rx(age=28, dx="急性支气管炎", icd="J20.9",
                     meds=[("注射用阿奇霉素", "0.5g", "qd", "iv", 5)])
        self.assertIn("wrong_route", _types(_run(rx)))

    def test_iv_ceftriaxone_for_pneumonia_is_appropriate_route(self):
        # CASE-093: ceftriaxone IV for moderate CAP — IV justified, no wrong_route.
        rx = make_rx(age=50, dx="社区获得性肺炎中度", icd="J18.9",
                     meds=[("注射用头孢曲松钠", "2g", "qd", "iv", 7)])
        self.assertNotIn("wrong_route", _types(_run(rx)))

    def test_surgical_prophylaxis_duration_too_long(self):
        rx = make_rx(age=50, dx="急性阑尾炎术后", icd="K35.80",
                     meds=[("头孢呋辛", "1.5g", "q8h", "iv", 7)])
        self.assertIn("duration_too_long", _types(_run(rx)))


class TestLackOfEvidenceRule(unittest.TestCase):
    def test_tcm_injection_for_common_cold(self):
        rx = make_rx(age=30, dx="普通感冒", icd="J00",
                     meds=[("喜炎平注射液", "250mg", "qd", "iv", 5)])
        self.assertIn("lack_of_evidence", _types(_run(rx)))


class TestEnsembleMerge(unittest.TestCase):
    def _v(self, vtype, drug):
        return Violation(type=vtype, drug=drug, description="d", severity="high",
                         verdict="violation", suggested_action="a")

    def test_merge_adds_missing_rule_findings(self):
        llm = [self._v("off_label_use", "阿奇霉素片")]
        rule = [self._v("overdose", "二甲双胍"), self._v("off_label_use", "阿奇霉素片")]
        merged = AuditOrchestrator._merge(llm, rule)
        types = {v.type for v in merged}
        self.assertEqual(types, {"off_label_use", "overdose"})
        self.assertEqual(len(merged), 2)  # dedup the duplicate off_label

    def test_merge_dedups_interaction_on_head_drug(self):
        # LLM "阿托伐他汀" and rule "阿托伐他汀+氟康唑" same type → one kept (LLM's).
        llm = [self._v("interaction", "阿托伐他汀")]
        rule = [self._v("interaction", "阿托伐他汀+氟康唑")]
        merged = AuditOrchestrator._merge(llm, rule)
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0].drug, "阿托伐他汀")  # LLM finding wins


class TestGoldenSetRegression(unittest.TestCase):
    """Run the rule engine over the full golden set: it must never fire on a
    compliant case (the property that makes the ensemble merge precision-safe).
    """

    def test_zero_false_positives_on_compliant(self):
        csv = Path(__file__).resolve().parents[2] / "测试数据" / "黄金集_100张处方.csv"
        if not csv.exists():
            self.skipTest("golden CSV not present")
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from eval.load_cases import load_golden

        auditor = RuleBasedAuditor()
        fp, detected, violation_total = [], 0, 0

        async def go():
            nonlocal detected, violation_total
            for c in load_golden(str(csv)):
                rep = await auditor.audit(c.prescription)
                if c.expected_outcome == "compliant":
                    if rep.violations:
                        fp.append((c.prescription.case_id,
                                   [v.type for v in rep.violations]))
                else:
                    violation_total += 1
                    if rep.violations:
                        detected += 1

        asyncio.run(go())
        self.assertEqual(fp, [], f"rule engine fired on compliant cases: {fp}")
        # Rule-only recall is a lower bound; guard against silent regression.
        self.assertGreaterEqual(detected / violation_total, 0.50)


if __name__ == "__main__":
    unittest.main()
