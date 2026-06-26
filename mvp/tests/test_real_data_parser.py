"""Tests — real-data robustness: Patient tolerates missing/loose demographics
(real clinical notes often omit age/gender) + parser retries stochastic LLM output.
"""
import unittest
from unittest.mock import patch

from app.core.exceptions import LLMError
from app.models.prescription import Patient


class TestPatientCoercion(unittest.TestCase):
    def test_age_none_ok(self):
        self.assertIsNone(Patient(age=None, gender="M").age)

    def test_age_from_chinese(self):
        self.assertEqual(Patient(age="28岁", gender="M").age, 28)

    def test_age_empty_to_none(self):
        self.assertIsNone(Patient(age="", gender="F").age)

    def test_gender_none_to_unknown(self):
        self.assertEqual(Patient(age=30, gender=None).gender, "U")

    def test_gender_chinese(self):
        self.assertEqual(Patient(gender="男").gender, "M")
        self.assertEqual(Patient(gender="女").gender, "F")

    def test_gender_default_unknown(self):
        self.assertEqual(Patient().gender, "U")

    def test_special_none_to_list(self):
        self.assertEqual(Patient(special=None).special, [])

    def test_special_str_to_list(self):
        self.assertEqual(Patient(special="孕妇").special, ["孕妇"])

    def test_the_shape_that_used_to_400(self):
        # DeepSeek returns all-null demographics when text omits them — must not raise.
        p = Patient(age=None, gender=None, special=None)
        self.assertEqual((p.age, p.gender, p.special), (None, "U", []))


_GOOD = {
    "medications": [{"name_cn": "阿莫西林", "dose": "0.5g", "frequency": "tid",
                     "route": "po", "duration_days": 7}],
    "diagnosis": [{"icd10": "J03.9", "text": "急性扁桃体炎"}],
    "patient": {"age": None, "gender": None, "special": None},
}


class TestParserRetry(unittest.IsolatedAsyncioTestCase):
    async def test_retries_transient_then_succeeds(self):
        calls = {"n": 0}

        async def fake(_prompt):
            calls["n"] += 1
            if calls["n"] == 1:
                raise LLMError("transient blip")
            return dict(_GOOD)

        with patch("app.services.parser.prescription.llm_complete_json", new=fake):
            from app.services.parser.prescription import parse_text
            rx = await parse_text("化脓性扁桃体炎 阿莫西林", case_id="T1")
        self.assertEqual(calls["n"], 2)
        self.assertEqual(rx.medications[0].name_cn, "阿莫西林")

    async def test_gives_up_after_max_attempts(self):
        async def always_fail(_prompt):
            raise LLMError("down")

        with patch("app.services.parser.prescription.llm_complete_json", new=always_fail):
            from app.services.parser.prescription import parse_text
            with self.assertRaises(LLMError):
                await parse_text("x", case_id="T2")


if __name__ == "__main__":
    unittest.main()
