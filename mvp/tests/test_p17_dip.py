"""P17 tests — DIP (病种分值付费) auditor. 信号基于「病种分值(权重) vs 成本」分值密度。"""
import unittest

from app.services.regulation.dip_auditor import _point_density, audit_dip


def _c(cid, org, weight, cost, vt="inpatient"):
    return {
        "claim_id": cid, "org_id": org, "org_name": org + "院", "visit_type": vt,
        "drg_weight": weight, "total_cost_cny": cost,
        "insurance_paid_cny": cost * 0.7, "diagnosis_icd10": "I50",
    }


class TestPointDensity(unittest.TestCase):
    def test_basic(self):
        # weight 2.0 per ¥10k cost
        self.assertAlmostEqual(_point_density({"drg_weight": 2.0, "total_cost_cny": 10000}), 2.0)

    def test_missing_returns_none(self):
        self.assertIsNone(_point_density({"drg_weight": 0, "total_cost_cny": 10000}))
        self.assertIsNone(_point_density({"drg_weight": 1.0, "total_cost_cny": 0}))


class TestDipAudit(unittest.TestCase):
    def _claims(self):
        cs = []
        # ORG-A: 高分值(权重2.0) + 低成本(4000) → 分值密度 5.0，远超同级 ≈1.2
        for i in range(6):
            cs.append(_c(f"A{i}", "ORG-A", 2.0, 4000))
        for i in range(6):
            cs.append(_c(f"B{i}", "ORG-B", 1.0, 8000))
        for i in range(6):
            cs.append(_c(f"C{i}", "ORG-C", 1.0, 8500))
        for i in range(6):
            cs.append(_c(f"D{i}", "ORG-D", 1.2, 9000))
        return cs

    def test_point_inflation_flags_outlier(self):
        leads = audit_dip(self._claims())
        infl = [l for l in leads if l.lead_type == "dip_point_inflation"]
        self.assertTrue(infl, "应检出分值套高(分值密度离群)")
        self.assertEqual(infl[0].org_id, "ORG-A")
        self.assertEqual(infl[0].module, "dip_auditor")

    def test_surplus_admission_flags_low_cost_high_weight(self):
        leads = audit_dip(self._claims())
        sa = [l for l in leads if l.lead_type == "dip_surplus_admission"]
        self.assertTrue(any(l.org_id == "ORG-A" for l in sa), "应检出低成本高分值入院")

    def test_too_few_orgs_no_crash(self):
        self.assertEqual(audit_dip([_c("x", "ORG-X", 2.0, 100)]), [])


if __name__ == "__main__":
    unittest.main()
