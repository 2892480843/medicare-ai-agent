"""P1 tests — event envelope round-trip + WebSocket hub fan-out.

Infra-free (no Redis / Celery), so they run in CI. The Redis Streams bus and the
Celery worker round-trip are verified separately against docker PG + Redis.
"""
import unittest

from app.services.events.events import (
    PrescriptionAudited,
    RiskFlagRaised,
    event_from_envelope,
)
from app.services.events.ws_hub import WebSocketHub


class TestEnvelopeRoundTrip(unittest.TestCase):
    def test_roundtrip_rebuilds_typed_event(self):
        ev = PrescriptionAudited(
            case_id="c", engine="llm+rule", violations_count=2,
            high_severity_count=1, org_id="O1",
        )
        env = ev.to_envelope()
        self.assertEqual(env["event_type"], "PrescriptionAudited")
        payload = {k: v for k, v in env.items() if k != "event_type"}
        back = event_from_envelope("PrescriptionAudited", payload)
        self.assertIsInstance(back, PrescriptionAudited)
        self.assertEqual(back.case_id, "c")
        self.assertEqual(back.org_id, "O1")
        self.assertEqual(back.high_severity_count, 1)

    def test_risk_flag_roundtrip(self):
        ev = RiskFlagRaised(dimension="org_risk", target_id="O7", level="red", risk_score=90.0)
        back = event_from_envelope("RiskFlagRaised", ev.model_dump())
        self.assertIsInstance(back, RiskFlagRaised)
        self.assertEqual(back.target_id, "O7")

    def test_unknown_type_returns_none(self):
        self.assertIsNone(event_from_envelope("NotAnEvent", {}))


class _FakeWS:
    def __init__(self, fail=False):
        self.sent = []
        self.fail = fail

    async def send_json(self, msg):
        if self.fail:
            raise RuntimeError("socket closed")
        self.sent.append(msg)


class TestWebSocketHub(unittest.IsolatedAsyncioTestCase):
    async def test_broadcast_and_prune_dead(self):
        hub = WebSocketHub()
        good, bad = _FakeWS(), _FakeWS(fail=True)
        hub._conns.add(good)
        hub._conns.add(bad)
        await hub.on_event(PrescriptionAudited(case_id="c", engine="llm", violations_count=0))
        self.assertEqual(len(good.sent), 1)
        self.assertEqual(good.sent[0]["event_type"], "PrescriptionAudited")
        self.assertIn(good, hub._conns)
        self.assertNotIn(bad, hub._conns)  # dead socket pruned

    async def test_no_clients_is_noop(self):
        hub = WebSocketHub()
        await hub.on_event(PrescriptionAudited(case_id="c", engine="llm", violations_count=0))
        self.assertEqual(hub.count, 0)


if __name__ == "__main__":
    unittest.main()
