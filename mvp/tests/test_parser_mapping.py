"""Tests for prescription parsing helpers and CSV row → Prescription mapping."""
import unittest

from app.api.batch import _parse_co_meds, _row_to_prescription, _safe_float


class TestSafeFloat(unittest.TestCase):
    def test_empty_and_none(self):
        self.assertIsNone(_safe_float(""))
        self.assertIsNone(_safe_float(None))
        self.assertIsNone(_safe_float("   "))

    def test_numbers(self):
        self.assertEqual(_safe_float("42"), 42.0)
        self.assertEqual(_safe_float("3.14"), 3.14)

    def test_garbage(self):
        self.assertIsNone(_safe_float("abc"))


class TestParseCoMeds(unittest.TestCase):
    def test_none_string(self):
        self.assertEqual(_parse_co_meds("none"), [])
        self.assertEqual(_parse_co_meds(""), [])

    def test_single_and_multiple(self):
        meds = _parse_co_meds("红霉素肠溶片|0.5g|qid|po|5")
        self.assertEqual(len(meds), 1)
        self.assertEqual(meds[0].name_cn, "红霉素肠溶片")
        self.assertEqual(meds[0].frequency, "qid")
        self.assertEqual(meds[0].duration_days, 5)

        meds2 = _parse_co_meds("药A|1g|bid|po|3;药B|2mg|qd|iv|10")
        self.assertEqual(len(meds2), 2)
        self.assertEqual(meds2[1].name_cn, "药B")

    def test_malformed_skipped(self):
        # too few fields → skipped, not raised
        self.assertEqual(_parse_co_meds("只有三个|字段|po"), [])


class TestRowToPrescription(unittest.TestCase):
    def _row(self, **over):
        base = dict(
            case_id="CASE-X", patient_age="68", patient_gender="F",
            patient_special="老年;肾功能不全",
            patient_cr_umol_l="132", patient_egfr="42", patient_alt="",
            diagnosis_icd10="E11.9", diagnosis_text="2型糖尿病",
            drug_name="二甲双胍片", drug_dose="1g", drug_freq="tid",
            drug_route="po", drug_duration_days="30",
            co_medications="none", expected_evidence_sources="", notes="",
            expected_outcome="violation", expected_violation_type="overdose",
            expected_severity="high",
        )
        base.update(over)
        return base

    def test_basic_mapping(self):
        rx = _row_to_prescription(self._row())
        self.assertEqual(rx.case_id, "CASE-X")
        self.assertEqual(rx.patient.age, 68)
        self.assertEqual(rx.patient.special, ["老年", "肾功能不全"])
        self.assertEqual(rx.patient.labs.eGFR, 42.0)
        self.assertEqual(rx.patient.labs.creatinine_umol_l, 132.0)
        self.assertEqual(len(rx.medications), 1)
        self.assertEqual(rx.medications[0].name_cn, "二甲双胍片")
        self.assertEqual(rx.medications[0].frequency, "tid")

    def test_special_none(self):
        rx = _row_to_prescription(self._row(patient_special="none"))
        self.assertEqual(rx.patient.special, [])

    def test_co_meds_appended(self):
        rx = _row_to_prescription(self._row(
            co_medications="红霉素肠溶片|0.5g|qid|po|5"
        ))
        self.assertEqual(len(rx.medications), 2)
        self.assertEqual(rx.medications[1].name_cn, "红霉素肠溶片")


if __name__ == "__main__":
    unittest.main()
