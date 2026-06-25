"""P0 architecture tests — event bus, decision router, CQRS command side.

All run on the in-process bus + JSON store (no PG / LLM / network), so they stay
CI-friendly. PostgresStore is exercised separately against docker PG.
"""
import asyncio
import os
import unittest

from app.config import settings
from app.services.cqrs.commands import CommandService
from app.services.decision.router import DecisionRouter
from app.services.events import (
    FeedbackSubmitted,
    InProcessEventBus,
    PrescriptionAudited,
    RiskFlagRaised,
    register_default_subscribers,
)
from app.services.storage.store import get_store, reset_store

from tests._helpers import make_rx, temp_store_path


def _violating_rx(case_id="P0-1"):
    # elderly + renal impairment + azithromycin for a viral URTI → rule hit
    return make_rx(
        case_id=case_id, age=70, special=["老年", "肾功能不全"], egfr=35.0,
        dx="急性上呼吸道感染", icd="J06",
        meds=[("阿奇霉素片", "500mg", "qd", "po", 5)],
    )


class TestEventBus(unittest.IsolatedAsyncioTestCase):
    async def test_publish_and_fanout(self):
        bus = InProcessEventBus()
        seen = []

        async def h(ev):
            seen.append(ev.event_type)

        bus.subscribe(PrescriptionAudited, h)
        await bus.publish(PrescriptionAudited(case_id="c", engine="rule", violations_count=0))
        await asyncio.sleep(0.03)
        self.assertEqual(seen, ["PrescriptionAudited"])

    async def test_high_severity_chains_risk_flag(self):
        bus = InProcessEventBus()
        register_default_subscribers(bus)  # wires risk_escalation
        got = []

        async def spy(ev):
            got.append(ev.target_id)

        bus.subscribe(RiskFlagRaised, spy)
        await bus.publish(PrescriptionAudited(
            case_id="c", engine="rule", violations_count=2,
            high_severity_count=2, org_id="ORG-1",
        ))
        await asyncio.sleep(0.05)
        self.assertEqual(got, ["ORG-1"])  # chained derived event

    async def test_no_org_no_chain(self):
        bus = InProcessEventBus()
        register_default_subscribers(bus)
        got = []

        async def spy(ev):
            got.append(ev)

        bus.subscribe(RiskFlagRaised, spy)
        await bus.publish(PrescriptionAudited(
            case_id="c", engine="rule", violations_count=1,
            high_severity_count=1, org_id=None,
        ))
        await asyncio.sleep(0.05)
        self.assertEqual(got, [])  # no org → no risk flag

    async def test_failing_handler_isolated(self):
        bus = InProcessEventBus()
        ok = []

        async def boom(ev):
            raise ValueError("handler blew up")

        async def fine(ev):
            ok.append(1)

        bus.subscribe(FeedbackSubmitted, boom)
        bus.subscribe(FeedbackSubmitted, fine)
        await bus.publish(FeedbackSubmitted(case_id="c", violation_index=0, verdict="correct"))
        await asyncio.sleep(0.03)
        self.assertEqual(ok, [1])  # good handler still ran


class TestDecisionRouter(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self._saved = (settings.agent_mode, settings.knows_mode)
        settings.agent_mode = "mock"
        settings.knows_mode = "mock"

    async def asyncTearDown(self):
        settings.agent_mode, settings.knows_mode = self._saved

    async def test_rule_first_short_circuits_on_hit(self):
        rep = await DecisionRouter(mode="rule_first").audit(_violating_rx())
        self.assertGreater(len(rep.violations), 0)
        self.assertEqual(rep.metadata.get("router"), "short_circuit")
        self.assertEqual(rep.metadata.get("engine"), "rule_first")

    async def test_ensemble_returns_report(self):
        rep = await DecisionRouter(mode="ensemble").audit(_violating_rx())
        self.assertEqual(rep.case_id, "P0-1")
        self.assertIn(rep.metadata.get("engine"), {"rule_engine", "llm", "llm+rule", "rule_fallback"})


class TestCommandService(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self._saved = (
            settings.agent_mode, settings.knows_mode,
            settings.store_backend, settings.audit_store_path,
        )
        settings.agent_mode = "mock"
        settings.knows_mode = "mock"
        settings.store_backend = "json"
        self._path = temp_store_path()
        settings.audit_store_path = self._path
        reset_store()
        self.bus = InProcessEventBus()
        self.events: list[str] = []

        async def rec(ev):
            self.events.append(ev.event_type)

        for et in (PrescriptionAudited, FeedbackSubmitted):
            self.bus.subscribe(et, rec)

    async def asyncTearDown(self):
        (settings.agent_mode, settings.knows_mode,
         settings.store_backend, settings.audit_store_path) = self._saved
        reset_store()
        if os.path.exists(self._path):
            os.remove(self._path)

    async def test_audit_persists_and_publishes(self):
        cmd = CommandService(knows=None, bus=self.bus)
        rep = await cmd.audit(_violating_rx(case_id="CMD-1"))
        await asyncio.sleep(0.05)
        self.assertIn("PrescriptionAudited", self.events)
        self.assertIsNotNone(await get_store().get_audit("CMD-1"))

    async def test_feedback_publishes(self):
        cmd = CommandService(knows=None, bus=self.bus)
        await cmd.audit(_violating_rx(case_id="CMD-2"))
        await cmd.submit_feedback("CMD-2", 0, "correct", None)
        await asyncio.sleep(0.05)
        self.assertIn("FeedbackSubmitted", self.events)


if __name__ == "__main__":
    unittest.main()
