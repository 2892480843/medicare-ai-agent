"""P22 tests — DurableConsumer interface (CI-safe, no Redis).

Durability + dead-letter behavior is verified live against real Redis (consumer
group delivery survives consumer downtime; poison messages → DLQ). This test
locks the registration interface without needing a broker.
"""
import unittest

from app.services.events import DurableConsumer
from app.services.events.events import FeedbackSubmitted, PrescriptionAudited


class TestDurableConsumerInterface(unittest.TestCase):
    def test_subscribe_registers_by_type_name(self):
        dc = DurableConsumer("redis://localhost:6380/0", group="g", consumer="c")

        async def h(_ev):
            return None

        dc.subscribe(PrescriptionAudited, h)
        dc.subscribe("FeedbackSubmitted", h)
        self.assertIn("PrescriptionAudited", dc._subs)
        self.assertIn("FeedbackSubmitted", dc._subs)

    def test_config_defaults(self):
        dc = DurableConsumer("redis://x", "grp", "cons")
        self.assertEqual(dc._group, "grp")
        self.assertEqual(dc._max, 5)
        self.assertEqual(dc._dlq, "el:events:dlq")


if __name__ == "__main__":
    unittest.main()
