"""Tests for the pure-Python Isolation Forest (F12)."""
import unittest

from app.services.regulation.iforest import (
    IsolationForest, _avg_path, detect_iforest_anomalies,
)


class TestIsolationForest(unittest.TestCase):
    def test_outlier_gets_highest_score(self):
        # tight cluster + one far outlier → outlier must isolate fastest
        X = [(float(i % 3), float(i % 2)) for i in range(60)]
        X.append((100.0, 100.0))
        f = IsolationForest(n_trees=100, sample_size=32, seed=1).fit(X)
        scores = [f.score(x) for x in X]
        self.assertEqual(max(range(len(X)), key=lambda i: scores[i]), len(X) - 1)
        self.assertGreater(scores[-1], 0.5)  # anomalous

    def test_deterministic_for_fixed_seed(self):
        X = [(float(i), float(i * 2)) for i in range(40)] + [(999.0, 1.0)]
        a = IsolationForest(seed=7).fit(X)
        b = IsolationForest(seed=7).fit(X)
        self.assertEqual([round(a.score(x), 6) for x in X],
                         [round(b.score(x), 6) for x in X])

    def test_avg_path_constant(self):
        self.assertEqual(_avg_path(1), 0.0)
        self.assertEqual(_avg_path(2), 1.0)
        self.assertGreater(_avg_path(256), _avg_path(8))

    def test_empty_fit_is_safe(self):
        self.assertEqual(IsolationForest().fit([]).score((1.0,)), 0.0)


class TestDetectIForestAnomalies(unittest.TestCase):
    def _claim(self, cid, drug_cost, total, los=None, aux=False):
        return {
            "claim_id": cid, "org_id": "ORG-X", "org_name": "X医院",
            "drug_name": "喜炎平注射液" if aux else "阿莫西林胶囊",
            "drug_total_cost_cny": drug_cost, "total_cost_cny": total,
            "insurance_paid_cny": total * 0.7,
            "visit_type": "inpatient" if los else "outpatient",
            "los_days": los, "drg_weight": 1.0 if los else None,
            "readmit_within_15d": False, "fraud_tag": "none",
        }

    def test_flags_high_value_outlier(self):
        claims = [self._claim(f"C{i}", 50, 80) for i in range(40)]
        claims.append(self._claim("OUTLIER", 900, 900, aux=True))
        leads = detect_iforest_anomalies(claims, contamination=0.1, seed=1)
        flagged = set()
        for l in leads:
            flagged.update(l.related_claims)
        self.assertIn("OUTLIER", flagged)
        self.assertTrue(all(l.module == "anomaly" for l in leads))
        self.assertTrue(all(l.evidence[0].metrics["method"] == "isolation_forest"
                            for l in leads))

    def test_small_input_returns_empty(self):
        self.assertEqual(detect_iforest_anomalies(
            [{"claim_id": "a", "total_cost_cny": 1}] * 4), [])


if __name__ == "__main__":
    unittest.main()
