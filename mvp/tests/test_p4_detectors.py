"""P4 tests — detector contract, config-rule detector (F12), registry."""
import unittest

from app.services.regulation.contract import (
    ConfigRuleDetector,
    DetectionContext,
    build_default_registry,
)


def _claim(cid, org, visit_type, total):
    return {
        "claim_id": cid, "org_id": org, "org_name": org + "院",
        "visit_type": visit_type, "total_cost_cny": total,
    }


class TestDetectionContext(unittest.TestCase):
    def test_grouping_helpers(self):
        ctx = DetectionContext(claims=[
            _claim("c1", "O1", "outpatient", 10),
            _claim("c2", "O1", "inpatient", 20),
            _claim("c3", "O2", "outpatient", 30),
        ])
        self.assertEqual(set(ctx.by_org().keys()), {"O1", "O2"})
        self.assertEqual(len(ctx.by_org()["O1"]), 2)


class TestConfigRuleDetector(unittest.TestCase):
    def test_threshold_and_filter(self):
        claims = [
            _claim("c1", "O1", "outpatient", 5000),   # match
            _claim("c2", "O1", "outpatient", 100),    # below threshold
            _claim("c3", "O2", "inpatient", 9999),    # filtered out (inpatient)
        ]
        cfg = {"rules": [{
            "id": "r1", "lead_type": "op_highcost",
            "filters": {"visit_type": "outpatient"},
            "field": "total_cost_cny", "op": "gt", "threshold": 3000,
            "severity": "medium", "description": "门诊畸高(>¥{threshold})",
        }]}
        leads = ConfigRuleDetector().detect(DetectionContext(claims=claims, config=cfg))
        self.assertEqual(len(leads), 1)
        self.assertEqual(leads[0].lead_type, "op_highcost")
        self.assertEqual(leads[0].org_id, "O1")
        self.assertIn("c1", leads[0].related_claims)
        self.assertIn("3000", leads[0].description)

    def test_f12_new_rule_is_data_not_code(self):
        # adding a brand-new detection rule = one config/DB row, no code change
        claims = [_claim("c1", "O1", "inpatient", 80000)]
        cfg = {"rules": [{
            "id": "r-mega", "lead_type": "inpatient_megacost",
            "field": "total_cost_cny", "op": "gt", "threshold": 50000,
            "severity": "high", "description": "住院巨额费用",
        }]}
        leads = ConfigRuleDetector().detect(DetectionContext(claims=claims, config=cfg))
        self.assertEqual(leads[0].lead_type, "inpatient_megacost")
        self.assertEqual(leads[0].severity, "high")


class TestRegistry(unittest.TestCase):
    def test_default_registry_has_all_detectors(self):
        reg = build_default_registry()
        for name in ("lead_miner", "fraud_detector", "drg_auditor",
                     "anomaly", "iforest", "config_rules"):
            self.assertIn(name, reg.names)

    def test_registry_is_resilient_to_detector_errors(self):
        # minimal claims missing fields → some detectors may raise; registry must
        # isolate failures and still return a list.
        reg = build_default_registry()
        claims = [_claim(f"c{i}", "O1", "outpatient", 100 + i) for i in range(10)]
        leads = reg.run(DetectionContext(claims=claims, config={"rules": []}))
        self.assertIsInstance(leads, list)


if __name__ == "__main__":
    unittest.main()
