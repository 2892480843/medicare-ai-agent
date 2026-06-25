"""Tests for the JSON-file-backed AuditStore (CRUD, batches, stats, feedback)."""
import asyncio
import os
import tempfile
import unittest

from app.models.audit import AuditReport, Violation
from app.models.evidence import Evidence
from app.models.prescription import (
    Diagnosis, Medication, Patient, PatientLabs, Prescription,
)
from app.services.storage.store import AuditStore
from tests._helpers import temp_store_path


def _report(cid="CASE-T1", vtype="overdose", amount=100.0):
    return AuditReport(
        case_id=cid,
        prescription=Prescription(
            case_id=cid, source="manual",
            patient=Patient(age=60, gender="M",
                            labs=PatientLabs(eGFR=40)),
            diagnosis=[Diagnosis(icd10="E11.9", text="2型糖尿病")],
            medications=[Medication(name_cn="二甲双胍片", dose="1g",
                                    frequency="tid", route="po", duration_days=30)],
        ),
        violations=[Violation(
            type=vtype, drug="二甲双胍片", description="d",
            severity="high", verdict="violation", reasoning_chain=["a", "b"],
            evidences=[Evidence(source="drug_label", title="t", snippet="s")],
            suggested_action="act", estimated_amount_cny=amount,
        )],
        total_estimated_amount_cny=amount,
        audit_duration_ms=1234,
    )


class TestStore(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.path = temp_store_path()
        self.store = AuditStore(self.path)

    async def asyncTearDown(self):
        if os.path.exists(self.path):
            os.remove(self.path)

    async def test_save_and_get(self):
        await self.store.save_audit(_report())
        got = await self.store.get_audit("CASE-T1")
        self.assertIsNotNone(got)
        self.assertEqual(got["violations_count"], 1)
        self.assertAlmostEqual(got["total_amount_cny"], 100.0)

    async def test_list_filters(self):
        await self.store.save_audit(_report("A", "overdose", 50), batch_id="b1")
        await self.store.save_audit(_report("B", "interaction", 70), batch_id="b1")
        # by batch
        self.assertEqual(len(await self.store.list_audits(batch_id="b1")), 2)
        self.assertEqual(len(await self.store.list_audits(batch_id="zzz")), 0)
        # by violation type
        got = await self.store.list_audits(violation_type="overdose")
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0]["case_id"], "A")
        # by severity
        self.assertEqual(len(await self.store.list_audits(severity="high")), 2)

    async def test_stats_aggregation(self):
        await self.store.save_audit(_report("A", "overdose", 50))
        await self.store.save_audit(_report("B", "interaction", 70))
        s = await self.store.stats()
        self.assertEqual(s["total_audits"], 2)
        self.assertEqual(s["total_violations"], 2)
        self.assertEqual(s["total_amount_cny"], 120.0)
        types = {d["type"]: d["count"] for d in s["by_type"]}
        self.assertEqual(types.get("overdose"), 1)
        self.assertEqual(types.get("interaction"), 1)

    async def test_batch_lifecycle(self):
        bid = await self.store.create_batch(total=2, source="test")
        self.assertEqual(bid, bid)
        await self.store.update_batch(bid, status="running")
        await self.store.increment_batch(bid)
        await self.store.increment_batch(bid)
        b = await self.store.get_batch(bid)
        self.assertEqual(b["processed"], 2)
        self.assertEqual(b["status"], "done")
        self.assertIsNotNone(b["completed_at"])

    async def test_feedback(self):
        await self.store.save_audit(_report())
        fb = await self.store.add_feedback("CASE-T1", 0, "correct", "ok")
        self.assertEqual(fb["verdict"], "correct")
        listed = await self.store.list_feedback()
        self.assertEqual(len(listed), 1)

    async def test_persistence(self):
        await self.store.save_audit(_report("PERSIST"))
        # New store reading the same file should see it
        s2 = AuditStore(self.path)
        self.assertIsNotNone(await s2.get_audit("PERSIST"))


if __name__ == "__main__":
    unittest.main()
