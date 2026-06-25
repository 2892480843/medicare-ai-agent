"""Tests for F9-F13 regulation detectors (pure functions, stdlib only)."""
import unittest

from app.services.regulation import (
    anomaly, drg_auditor, fraud_detector, lead_miner, risk_engine,
    stats_utils,
)
from app.services.settlement.generator import generate_settlements


def _claims():
    """Fresh synthetic claims with planted anomalies."""
    return [c.model_dump() for c in generate_settlements(seed=2026)]


class TestStatsUtils(unittest.TestCase):
    def test_percentile_and_zscore(self):
        xs = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
        self.assertAlmostEqual(stats_utils.percentile(xs, 50), 5.5, places=1)
        self.assertAlmostEqual(stats_utils.percentile(xs, 0), 1.0)
        self.assertAlmostEqual(stats_utils.percentile(xs, 100), 10.0)
        z = stats_utils.zscore(10.0, xs)
        self.assertGreater(z, 1.5)

    def test_risk_from_z_monotonic(self):
        self.assertGreaterEqual(
            stats_utils.risk_from_z(3.0), stats_utils.risk_from_z(1.0)
        )
        self.assertLessEqual(stats_utils.risk_from_z(0.0), 5.0)

    def test_iqr_outlier(self):
        xs = [1.0] * 10 + [100.0]
        self.assertTrue(stats_utils.is_outlier_iqr(100.0, xs))
        self.assertFalse(stats_utils.is_outlier_iqr(1.0, xs))


class TestSettlementGenerator(unittest.TestCase):
    def test_generates_with_planted_anomalies(self):
        claims = _claims()
        self.assertGreater(len(claims), 80)
        tags = {c["fraud_tag"] for c in claims}
        # at least some planted anomalies present
        self.assertTrue(tags - {"none"})
        # inpatient claims have DRG
        inpatient = [c for c in claims if c["visit_type"] == "inpatient"]
        self.assertTrue(all(c.get("drg_code") for c in inpatient))


class TestLeadMiner(unittest.TestCase):
    def test_mines_without_error(self):
        leads = lead_miner.mine_leads(_claims())
        self.assertIsInstance(leads, list)
        # each lead well-formed
        for l in leads:
            self.assertGreater(l.risk_score, 0)
            self.assertTrue(l.evidence)

    def test_dedup(self):
        leads = lead_miner.mine_leads(_claims())
        keys = [(l.lead_type, l.org_id, l.doctor_id, l.drug) for l in leads]
        self.assertEqual(len(keys), len(set(keys)))


class TestFraudDetector(unittest.TestCase):
    def test_detects_patterns(self):
        leads = fraud_detector.detect_fraud(_claims())
        types = {l.lead_type for l in leads}
        # the generator plants split/bed-renting/swap; at least some caught
        self.assertTrue(types & {"split_hospitalization", "bed_renting",
                                  "swap_high_value_drug", "referral_kickback"})

    def test_split_hospitalization_points_to_planted_org(self):
        claims = _claims()
        leads = fraud_detector.detect_fraud(claims)
        split = [l for l in leads if l.lead_type == "split_hospitalization"]
        if split:
            # planted splits skew to ORG-06
            orgs = {l.org_id for l in split}
            planted_orgs = {c["org_id"] for c in claims
                             if c.get("fraud_tag") == "split_hospitalization"}
            self.assertTrue(orgs & planted_orgs)


class TestDrgAuditor(unittest.TestCase):
    def test_audits_without_error(self):
        leads = drg_auditor.audit_drg(_claims())
        self.assertIsInstance(leads, list)
        for l in leads:
            self.assertIn(l.lead_type, {
                "drg_upcoding", "low_bar_admission",
                "split_hospitalization", "service_skimming",
            })


class TestRiskEngine(unittest.TestCase):
    def test_fund_risk_fields(self):
        r = risk_engine.assess_fund_risk(_claims())
        self.assertIn("solvency_months", r)
        self.assertIn("monthly_series", r)
        self.assertGreater(len(r["monthly_series"]), 0)
        self.assertIn("fund_level", r)

    def test_org_cards(self):
        r = risk_engine.assess_org_risk(_claims())
        self.assertGreater(len(r["cards"]), 0)
        for c in r["cards"]:
            self.assertIn(c["level"], ("red", "yellow", "blue"))
            self.assertGreaterEqual(c["risk_score"], 0)

    def test_forecast_nonneg(self):
        self.assertGreaterEqual(risk_engine._forecast_next([10, 12, 14]), 0)


class TestAnomaly(unittest.TestCase):
    def test_discover_and_promote(self):
        leads = anomaly.discover_novel_anomalies(_claims())
        self.assertIsInstance(leads, list)
        rule = anomaly.make_rule(
            "novel_pattern", "ORG-01", "阿奇霉素片", "测试", {"z_score_min": 2.0}
        )
        self.assertTrue(rule["id"].startswith("RULE-"))
        self.assertEqual(rule["status"], "active")


class TestCopilotContext(unittest.TestCase):
    def test_context_is_built_from_claims(self):
        # seed store data so build_data_context has something to read
        import asyncio
        from app.services.seed import seed_settlements, clear_all
        from app.services.agent.copilot import build_data_context
        asyncio.run(clear_all())
        asyncio.run(seed_settlements())
        ctx = asyncio.run(build_data_context())
        self.assertIn("监管数据", ctx)
        self.assertIn("结算记录总数", ctx)


class TestEmptyDataRobustness(unittest.TestCase):
    """All detectors must degrade gracefully on empty claims (no crash)."""

    def test_all_detectors_on_empty(self):
        empty: list[dict] = []
        self.assertEqual(lead_miner.mine_leads(empty), [])
        self.assertEqual(fraud_detector.detect_fraud(empty), [])
        self.assertEqual(drg_auditor.audit_drg(empty), [])
        self.assertEqual(anomaly.discover_novel_anomalies(empty), [])
        # risk engine returns a well-formed dict, not raises
        fund = risk_engine.assess_fund_risk(empty)
        self.assertEqual(fund["fund_level"], "blue")
        self.assertEqual(len(risk_engine.assess_org_risk(empty)["cards"]), 0)

    def test_store_regulation_stats_empty(self):
        import asyncio
        from app.services.seed import clear_all
        from app.services.storage.store import get_store
        asyncio.run(clear_all())
        rs = asyncio.run(get_store().regulation_stats())
        self.assertEqual(rs["claims_total"], 0)
        self.assertEqual(rs["leads_total"], 0)
        self.assertEqual(rs["by_category"], [])

    def test_make_rule_id_collision_resistant(self):
        r1 = anomaly.make_rule("novel_pattern", "ORG-01", "阿奇霉素", "d1", {})
        r2 = anomaly.make_rule("novel_pattern", "ORG-01", "阿奇霉素", "d1", {})
        r3 = anomaly.make_rule("novel_pattern", "ORG-02", "阿奇霉素", "d1", {})
        self.assertEqual(r1["id"], r2["id"])  # same inputs → same id
        self.assertNotEqual(r1["id"], r3["id"])  # different org → different id


if __name__ == "__main__":
    unittest.main()
