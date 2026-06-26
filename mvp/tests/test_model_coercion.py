"""Prescription model coercion — robustness to LLM-shaped output.

The LLM parser can emit icd10=null, dose as int, duration as "5天", and
upper-case freq/route. The models coerce these instead of raising, so
/audit/from-text doesn't 400 on a live LLM key (the regex fallback already
handled them).
"""
import unittest

from app.models.prescription import Diagnosis, Medication, Prescription


class TestDiagnosisCoercion(unittest.TestCase):
    def test_null_icd10_defaults(self):
        self.assertEqual(Diagnosis(icd10=None, text="感冒").icd10, "R69")

    def test_missing_icd10_defaults(self):
        self.assertEqual(Diagnosis(text="感冒").icd10, "R69")

    def test_null_text(self):
        self.assertEqual(Diagnosis(icd10="J06.9", text=None).text, "")


class TestMedicationCoercion(unittest.TestCase):
    def test_int_dose_to_str(self):
        self.assertEqual(Medication(name_cn="x", dose=500, frequency="qd", route="po").dose, "500")

    def test_duration_string(self):
        m = Medication(name_cn="x", dose="1g", frequency="qd", route="po", duration_days="5天")
        self.assertEqual(m.duration_days, 5)

    def test_uppercase_freq_route(self):
        m = Medication(name_cn="x", dose="1g", frequency="BID", route="PO", duration_days=3)
        self.assertEqual((m.frequency, m.route), ("bid", "po"))

    def test_offlist_freq_falls_back(self):
        m = Medication(name_cn="x", dose="1g", frequency="每日一次", route="口服", duration_days=3)
        self.assertEqual((m.frequency, m.route), ("qd", "po"))

    def test_valid_inputs_unchanged(self):
        m = Medication(name_cn="阿奇霉素片", dose="500mg", frequency="qd", route="po", duration_days=5)
        self.assertEqual((m.dose, m.frequency, m.route, m.duration_days), ("500mg", "qd", "po", 5))


class TestPrescriptionFromLLMShape(unittest.TestCase):
    def test_llm_shaped_dict_constructs(self):
        p = Prescription(
            case_id="X",
            patient={"age": 74, "gender": "F"},
            diagnosis=[{"icd10": None, "text": "急性上呼吸道感染"}],
            medications=[{"name_cn": "阿奇霉素片", "dose": 500, "frequency": "QD",
                          "route": "PO", "duration_days": "5天"}],
        )
        self.assertEqual(p.diagnosis[0].icd10, "R69")
        self.assertEqual(p.medications[0].dose, "500")
        self.assertEqual(p.medications[0].duration_days, 5)


if __name__ == "__main__":
    unittest.main()
