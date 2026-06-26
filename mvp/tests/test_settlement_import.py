"""Tests — real settlement CSV importer (Chinese header aliases, coercion, sample file)."""
import unittest
from pathlib import Path

from app.services.settlement.importer import parse_settlements_csv

_SAMPLE = Path(__file__).resolve().parents[2] / "测试数据" / "结算样例_真实格式.csv"


class TestSettlementImporter(unittest.TestCase):
    def test_chinese_headers_mapped(self):
        text = "机构编码,机构名称,就诊类型,总费用,医保支付,诊断编码\nH1,甲医院,住院,9800,6860,I50.9\n"
        rows, errors = parse_settlements_csv(text)
        self.assertEqual(len(rows), 1)
        self.assertEqual(errors, [])
        r = rows[0]
        self.assertEqual(r["org_id"], "H1")
        self.assertEqual(r["org_name"], "甲医院")
        self.assertEqual(r["visit_type"], "inpatient")
        self.assertEqual(r["total_cost_cny"], 9800.0)
        self.assertEqual(r["diagnosis_icd10"], "I50.9")

    def test_visit_type_outpatient_and_thousands_sep(self):
        rows, _ = parse_settlements_csv("机构编码,总费用,就诊类型\nH1,\"1,250.5\",门诊\n")
        self.assertEqual(rows[0]["visit_type"], "outpatient")
        self.assertEqual(rows[0]["total_cost_cny"], 1250.5)

    def test_missing_total_cost_column_errors(self):
        rows, errors = parse_settlements_csv("机构编码,诊断编码\nH1,J06.9\n")
        self.assertEqual(rows, [])
        self.assertTrue(errors and "总费用" in errors[0])

    def test_sparse_row_gets_defaults(self):
        # only org + cost → still loads with sensible defaults
        rows, errors = parse_settlements_csv("机构编码,总费用\nH9,500\n")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["visit_type"], "outpatient")
        self.assertEqual(rows[0]["fraud_tag"], "none")
        self.assertTrue(rows[0]["claim_id"])

    def test_real_sample_file_loads_clean(self):
        self.assertTrue(_SAMPLE.exists(), "样例 CSV 缺失")
        rows, errors = parse_settlements_csv(_SAMPLE.read_text(encoding="utf-8"))
        self.assertEqual(errors, [])
        self.assertEqual(len(rows), 10)
        inpatient = [r for r in rows if r["visit_type"] == "inpatient"]
        self.assertTrue(inpatient and all(r.get("dip_score") for r in inpatient))


if __name__ == "__main__":
    unittest.main()
