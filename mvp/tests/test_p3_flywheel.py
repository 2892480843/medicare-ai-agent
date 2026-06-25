"""P3 tests — hashing embedder (pure). pgvector store/flywheel verified vs PG."""
import math
import unittest

from app.services.knowledge.embedder import HashingEmbedder
from app.services.knowledge.flywheel import build_fewshot_block


def _cos(a, b):
    return sum(x * y for x, y in zip(a, b))


class TestHashingEmbedder(unittest.TestCase):
    def test_dim_and_unit_norm(self):
        e = HashingEmbedder(dim=128)
        v = e.embed("阿奇霉素 急性上呼吸道感染")
        self.assertEqual(len(v), 128)
        self.assertAlmostEqual(math.sqrt(sum(x * x for x in v)), 1.0, places=5)

    def test_deterministic(self):
        e = HashingEmbedder()
        self.assertEqual(e.embed("同一段文本 abc"), e.embed("同一段文本 abc"))

    def test_similar_beats_unrelated(self):
        e = HashingEmbedder(dim=256)
        base = e.embed("阿奇霉素 急性上呼吸道感染 老年 肾功能不全")
        similar = e.embed("阿奇霉素 急性上呼吸道感染 老年")
        unrelated = e.embed("华法林 心房颤动 抗凝治疗 INR")
        self.assertGreater(_cos(base, similar), _cos(base, unrelated))

    def test_empty_is_safe(self):
        self.assertEqual(len(HashingEmbedder(dim=64).embed("")), 64)


class TestFewShotBlock(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(build_fewshot_block([]), "")

    def test_formats_with_verdict(self):
        block = build_fewshot_block([
            {"similarity": 0.9, "text": "诊断: 感冒 | 用药: 阿奇霉素", "verdict": "correct"},
        ])
        self.assertIn("阿奇霉素", block)
        self.assertIn("correct", block)


if __name__ == "__main__":
    unittest.main()
