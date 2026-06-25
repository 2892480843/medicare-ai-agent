"""Tests for KnowS cache key derivation + mock client fixture matching."""
import unittest

from app.services.knows.cache import EvidenceCache
from app.services.knows.mock_client import MockKnowsClient


class TestCacheKey(unittest.TestCase):
    def test_make_key_is_deterministic(self):
        a = EvidenceCache.make_key("/evidences/drug-label", {"drug": "二甲双胍"})
        b = EvidenceCache.make_key("/evidences/drug-label", {"drug": "二甲双胍"})
        self.assertEqual(a, b)

    def test_make_key_order_independent(self):
        a = EvidenceCache.make_key("/x", {"a": 1, "b": 2})
        b = EvidenceCache.make_key("/x", {"b": 2, "a": 1})
        self.assertEqual(a, b)

    def test_make_key_differs_by_endpoint(self):
        a = EvidenceCache.make_key("/evidences/drug-label", {"q": "x"})
        b = EvidenceCache.make_key("/evidences/guide", {"q": "x"})
        self.assertNotEqual(a, b)


class TestMockKnowsClient(unittest.TestCase):
    def setUp(self):
        self.c = MockKnowsClient()

    def test_known_drug_label_hit(self):
        import asyncio
        ev = asyncio.run(self.c.search_drug_label("二甲双胍"))
        self.assertEqual(len(ev), 1)
        self.assertEqual(ev[0].source, "drug_label")
        self.assertIn("适应症", ev[0].snippet)

    def test_unknown_drug_label_miss(self):
        import asyncio
        ev = asyncio.run(self.c.search_drug_label("不存在的药XYZ"))
        self.assertEqual(ev, [])

    def test_guide_hit_on_keyword(self):
        import asyncio
        ev = asyncio.run(self.c.search_guide("病毒性感冒 上呼吸道感染"))
        self.assertTrue(any("抗菌药物" in e.title for e in ev))

    def test_paper_interaction_hit(self):
        import asyncio
        ev = asyncio.run(self.c.search_paper_en("simvastatin erythromycin"))
        self.assertTrue(any("simvastatin" in e.title.lower() for e in ev))

    def test_trial_always_empty(self):
        import asyncio
        self.assertEqual(asyncio.run(self.c.search_trial("anything")), [])


if __name__ == "__main__":
    unittest.main()
