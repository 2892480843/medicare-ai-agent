"""Smoke test: run the rule engine over the golden set.

Asserts the rule engine (the no-LLM fallback) runs end-to-end without errors
and hits a reasonable binary-recall floor with **zero false positives** on the
compliant set — precision matters more than recall for an audit tool that must
never wrongly accuse a compliant prescription.
"""
import asyncio
import csv
import os
import unittest
from pathlib import Path

from app.api.batch import _row_to_prescription
from app.services.agent.rule_engine import RuleBasedAuditor

GOLDEN_CSV = (
    Path(__file__).resolve().parents[2] / "测试数据" / "黄金集_100张处方.csv"
)


@unittest.skipUnless(GOLDEN_CSV.exists(), "golden CSV not found")
class TestGoldenSmoke(unittest.TestCase):
    def test_rule_engine_runs_full_set(self):
        rows = list(csv.DictReader(GOLDEN_CSV.open(encoding="utf-8")))
        self.assertGreater(len(rows), 50)
        auditor = RuleBasedAuditor()

        tp = fp = fn = tn = 0
        errors = 0
        for row in rows:
            rx = _row_to_prescription(row)
            try:
                report = asyncio.run(auditor.audit(rx))
            except Exception:
                errors += 1
                continue
            has = len(report.violations) > 0
            expect = row["expected_outcome"] != "compliant"
            if expect:
                if has:
                    tp += 1
                else:
                    fn += 1
            else:
                if has:
                    fp += 1
                else:
                    tn += 1

        self.assertEqual(errors, 0, "no rule should raise on the golden set")
        # Zero false positives is the hard contract for a fallback auditor.
        self.assertEqual(fp, 0, f"rule engine produced {fp} false positives")
        # Reasonable recall floor (rules are intentionally narrow/precise).
        pos = tp + fn
        self.assertGreater(pos, 0)
        recall = tp / pos
        self.assertGreaterEqual(
            recall, 0.30,
            f"binary recall {recall:.1%} below 30% floor",
        )


if __name__ == "__main__":
    unittest.main()
