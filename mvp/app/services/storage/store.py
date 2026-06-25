"""Audit storage layer.

``StoreProtocol`` is the seam: every persistence call in the app goes through
this interface, so the concrete backend is swappable without touching API
routes or detectors. ``AuditStore`` below is the JSON-file implementation
(MVP default); a future ``PostgresStore`` only has to satisfy the same
interface and ``get_store()`` picks the backend by config — see
生产架构演进方案.md §3.1.

Trade-off: SQLite/Postgres would be production-grade. For an MVP demo with
<10k audits, a single JSON file + asyncio.Lock is simpler and zero-config.
Swap to SQLAlchemy when concurrent writes become real.
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol
from uuid import uuid4

from app.core.logger import logger
from app.models.audit import AuditReport


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class StoreProtocol(Protocol):
    """Persistence interface the rest of the app depends on.

    Any backend (JSON file, Postgres, ...) that implements these 23 methods
    is a drop-in for ``get_store()``. Business code (API routes, detectors,
    copilot) imports only this contract, never a concrete store.
    """

    # ---------- audits ----------
    async def save_audit(self, report: AuditReport, batch_id: str | None = None) -> None: ...
    async def list_audits(
        self, limit: int = 50, offset: int = 0, batch_id: str | None = None,
        violation_type: str | None = None, severity: str | None = None,
    ) -> list[dict]: ...
    async def count_audits(self) -> int: ...
    async def get_audit(self, case_id: str) -> dict | None: ...

    # ---------- feedback ----------
    async def add_feedback(
        self, case_id: str, violation_index: int, verdict: str, comment: str | None,
    ) -> dict: ...
    async def list_feedback(self, limit: int = 100) -> list[dict]: ...

    # ---------- batches ----------
    async def create_batch(self, total: int, source: str) -> str: ...
    async def update_batch(self, batch_id: str, **updates) -> None: ...
    async def increment_batch(self, batch_id: str, failed: bool = False) -> None: ...
    async def get_batch(self, batch_id: str) -> dict | None: ...
    async def list_batches(self, limit: int = 20) -> list[dict]: ...

    # ---------- stats ----------
    async def stats(self) -> dict: ...
    async def regulation_stats(self) -> dict: ...

    # ---------- settlements (F9-F13 claims data) ----------
    async def set_settlements(self, claims: list[dict]) -> None: ...
    async def list_settlements(
        self, org_id: str | None = None, visit_type: str | None = None,
        limit: int = 10000,
    ) -> list[dict]: ...
    async def claims_count(self) -> int: ...

    # ---------- leads (F9/F10/F11/F12 output) ----------
    async def replace_leads(self, leads: list[dict], module: str | None = None) -> None: ...
    async def list_leads(
        self, module: str | None = None, lead_type: str | None = None,
        min_score: float = 0.0, limit: int = 100,
    ) -> list[dict]: ...

    # ---------- risk flags (F13) ----------
    async def replace_risk_flags(self, flags: list[dict]) -> None: ...
    async def list_risk_flags(self, limit: int = 100) -> list[dict]: ...

    # ---------- promoted rules (F12) ----------
    async def add_promoted_rule(self, rule: dict) -> None: ...
    async def list_promoted_rules(self, limit: int = 100) -> list[dict]: ...
    async def clear_regulation_data(self) -> None: ...


class AuditStore:
    def __init__(self, path: str = "audit_store.json"):
        self.path = Path(path)
        self.audits: dict[str, dict] = {}
        self.feedback: list[dict] = []
        self.batches: dict[str, dict] = {}
        self.settlements: list[dict] = []      # F9-F13 claims data
        self.leads: list[dict] = []            # mined leads (F9/F10/F11/F12)
        self.risk_flags: list[dict] = []       # risk indicators (F13)
        self.promoted_rules: list[dict] = []   # F12 self-evolved rules
        self._lock = asyncio.Lock()
        self._load()

    def _load(self):
        if not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.audits = data.get("audits", {})
            self.feedback = data.get("feedback", [])
            self.batches = data.get("batches", {})
            self.settlements = data.get("settlements", [])
            self.leads = data.get("leads", [])
            self.risk_flags = data.get("risk_flags", [])
            self.promoted_rules = data.get("promoted_rules", [])
            logger.info(
                f"[store] loaded {len(self.audits)} audits, "
                f"{len(self.feedback)} feedback, {len(self.batches)} batches, "
                f"{len(self.settlements)} settlements"
            )
        except Exception as e:
            logger.warning(f"[store] load failed: {e}; starting fresh")

    def _persist_sync(self):
        data = {
            "audits": self.audits,
            "feedback": self.feedback,
            "batches": self.batches,
            "settlements": self.settlements,
            "leads": self.leads,
            "risk_flags": self.risk_flags,
            "promoted_rules": self.promoted_rules,
        }
        text = json.dumps(data, ensure_ascii=False, indent=2, default=str)
        self.path.write_text(text, encoding="utf-8")

    async def _persist(self):
        await asyncio.to_thread(self._persist_sync)

    # ---------- audits ----------

    async def save_audit(
        self,
        report: AuditReport,
        batch_id: str | None = None,
    ):
        async with self._lock:
            self.audits[report.case_id] = {
                "case_id": report.case_id,
                "audited_at": _now(),
                "violations_count": len(report.violations),
                "total_amount_cny": report.total_estimated_amount_cny,
                "duration_ms": report.audit_duration_ms,
                "batch_id": batch_id,
                "violations": [v.model_dump() for v in report.violations],
                "prescription": report.prescription.model_dump(),
            }
            await self._persist()

    async def list_audits(
        self,
        limit: int = 50,
        offset: int = 0,
        batch_id: str | None = None,
        violation_type: str | None = None,
        severity: str | None = None,
    ) -> list[dict]:
        items = list(self.audits.values())
        if batch_id:
            items = [a for a in items if a.get("batch_id") == batch_id]
        if violation_type:
            items = [
                a for a in items
                if any(v.get("type") == violation_type for v in a.get("violations", []))
            ]
        if severity:
            items = [
                a for a in items
                if any(v.get("severity") == severity for v in a.get("violations", []))
            ]
        items.sort(key=lambda a: a.get("audited_at", ""), reverse=True)
        return items[offset:offset + limit]

    async def count_audits(self) -> int:
        return len(self.audits)

    async def get_audit(self, case_id: str) -> dict | None:
        return self.audits.get(case_id)

    # ---------- feedback ----------

    async def add_feedback(
        self,
        case_id: str,
        violation_index: int,
        verdict: str,
        comment: str | None,
    ) -> dict:
        async with self._lock:
            item = {
                "id": uuid4().hex[:12],
                "case_id": case_id,
                "violation_index": violation_index,
                "verdict": verdict,
                "comment": comment,
                "created_at": _now(),
            }
            self.feedback.append(item)
            await self._persist()
            return item

    async def list_feedback(self, limit: int = 100) -> list[dict]:
        return list(reversed(self.feedback))[:limit]

    # ---------- batches ----------

    async def create_batch(self, total: int, source: str) -> str:
        batch_id = uuid4().hex[:8]
        async with self._lock:
            self.batches[batch_id] = {
                "id": batch_id,
                "total": total,
                "processed": 0,
                "failed": 0,
                "status": "queued",
                "source": source,
                "created_at": _now(),
                "completed_at": None,
            }
            await self._persist()
        return batch_id

    async def update_batch(self, batch_id: str, **updates):
        async with self._lock:
            if batch_id not in self.batches:
                return
            self.batches[batch_id].update(updates)
            await self._persist()

    async def increment_batch(self, batch_id: str, failed: bool = False):
        async with self._lock:
            b = self.batches.get(batch_id)
            if not b:
                return
            b["processed"] = b.get("processed", 0) + 1
            if failed:
                b["failed"] = b.get("failed", 0) + 1
            if b["processed"] >= b.get("total", 0):
                b["status"] = "done"
                b["completed_at"] = _now()
            else:
                b["status"] = "running"
            await self._persist()

    async def get_batch(self, batch_id: str) -> dict | None:
        return self.batches.get(batch_id)

    async def list_batches(self, limit: int = 20) -> list[dict]:
        items = list(self.batches.values())
        items.sort(key=lambda b: b.get("created_at", ""), reverse=True)
        return items[:limit]

    # ---------- stats ----------

    async def stats(self) -> dict:
        audits = list(self.audits.values())
        total_audits = len(audits)
        total_violations = sum(a.get("violations_count", 0) for a in audits)
        total_amount = sum(a.get("total_amount_cny", 0) or 0 for a in audits)

        type_counter: dict[str, int] = {}
        sev_counter: dict[str, int] = {}
        drug_counter: dict[str, dict] = {}
        durations: list[float] = []

        for a in audits:
            durations.append(a.get("duration_ms", 0) or 0)
            for v in a.get("violations", []):
                t = v.get("type", "unknown")
                s = v.get("severity", "unknown")
                d = v.get("drug", "unknown")
                type_counter[t] = type_counter.get(t, 0) + 1
                sev_counter[s] = sev_counter.get(s, 0) + 1
                drug_counter.setdefault(d, {"count": 0, "amount": 0})
                drug_counter[d]["count"] += 1
                drug_counter[d]["amount"] += v.get("estimated_amount_cny") or 0

        top_drugs = sorted(
            [{"drug": d, **stats} for d, stats in drug_counter.items()],
            key=lambda x: -x["count"],
        )[:10]

        day_counter: dict[str, int] = {}
        for a in audits:
            day = (a.get("audited_at") or "")[:10]
            if day:
                day_counter[day] = day_counter.get(day, 0) + a.get("violations_count", 0)
        by_day = sorted(
            [{"date": d, "violations": n} for d, n in day_counter.items()],
            key=lambda x: x["date"],
        )

        avg_duration = sum(durations) / len(durations) if durations else 0

        return {
            "total_audits": total_audits,
            "total_violations": total_violations,
            "total_amount_cny": total_amount,
            "avg_duration_ms": avg_duration,
            "by_type": [{"type": k, "count": v} for k, v in
                        sorted(type_counter.items(), key=lambda kv: -kv[1])],
            "by_severity": [{"severity": k, "count": v} for k, v in sev_counter.items()],
            "top_drugs": top_drugs,
            "by_day": by_day,
        }

    async def regulation_stats(self) -> dict:
        """Aggregated regulation KPIs for the dashboard (F9-F13 view).

        Sums claims spend, categorizes leads by supervisory domain
        (用药违规/骗保/DRG), and surfaces fund + org risk signals.
        """
        claims = self.settlements
        # violation-category buckets: 用药违规/骗保/DRG/异常线索
        cat_map = {
            "swap_high_value_drug": "骗保行为", "inflated_frequency": "骗保行为",
            "split_hospitalization": "骗保行为", "bed_renting": "骗保行为",
            "referral_kickback": "骗保行为",
            "drg_upcoding": "DRG违规", "low_bar_admission": "DRG违规",
            "service_skimming": "DRG违规",
            "drug_dx_anomaly": "用药违规", "doctor_outlier": "用药违规",
            "org_cost_outlier": "用药违规", "drug_surge": "用药违规",
            "novel_pattern": "异常线索",
        }
        cat_counter: dict[str, int] = {}
        org_lead: dict[str, float] = {}
        for l in self.leads:
            cat = cat_map.get(l.get("lead_type", ""), "异常线索")
            cat_counter[cat] = cat_counter.get(cat, 0) + 1
            org = l.get("org_name") or l.get("org_id")
            if org:
                org_lead[org] = max(org_lead.get(org, 0), l.get("risk_score", 0))

        total_claims = len(claims)
        total_paid = sum((c.get("insurance_paid_cny", 0) or 0) for c in claims)
        total_suspect = sum(
            (c.get("insurance_paid_cny", 0) or 0) for c in claims
            if c.get("fraud_tag") and c["fraud_tag"] != "none"
        )
        red_yellow = sum(1 for f in self.risk_flags if f.get("level") in ("red", "yellow"))

        top_risky_orgs = sorted(
            [{"org": o, "score": s} for o, s in org_lead.items()],
            key=lambda x: -x["score"],
        )[:8]

        return {
            "claims_total": total_claims,
            "insurance_paid_cny": round(total_paid, 2),
            "suspect_exposure_cny": round(total_suspect, 2),
            "leads_total": len(self.leads),
            "by_category": [{"category": k, "count": v} for k, v in
                            sorted(cat_counter.items(), key=lambda kv: -kv[1])],
            "top_risky_orgs": top_risky_orgs,
            "risk_flags_total": len(self.risk_flags),
            "red_yellow_orgs": red_yellow,
        }

    # ---------- settlements (F9-F13 claims data) ----------

    async def set_settlements(self, claims: list[dict]):
        async with self._lock:
            self.settlements = claims
            await self._persist()

    async def list_settlements(
        self, org_id: str | None = None, visit_type: str | None = None,
        limit: int = 10000,
    ) -> list[dict]:
        items = self.settlements
        if org_id:
            items = [s for s in items if s.get("org_id") == org_id]
        if visit_type:
            items = [s for s in items if s.get("visit_type") == visit_type]
        return items[:limit]

    async def claims_count(self) -> int:
        return len(self.settlements)

    # ---------- leads (F9/F10/F11/F12 output) ----------

    async def replace_leads(self, leads: list[dict], module: str | None = None):
        async with self._lock:
            if module:
                self.leads = [l for l in self.leads if l.get("module") != module]
            self.leads.extend(leads)
            # keep newest first, cap
            self.leads = self.leads[-5000:]
            await self._persist()

    async def list_leads(
        self, module: str | None = None, lead_type: str | None = None,
        min_score: float = 0.0, limit: int = 100,
    ) -> list[dict]:
        items = [
            l for l in self.leads
            if (not module or l.get("module") == module)
            and (not lead_type or l.get("lead_type") == lead_type)
            and (l.get("risk_score", 0) >= min_score)
        ]
        items.sort(key=lambda l: l.get("risk_score", 0), reverse=True)
        return items[:limit]

    # ---------- risk flags (F13) ----------

    async def replace_risk_flags(self, flags: list[dict]):
        async with self._lock:
            self.risk_flags = flags
            await self._persist()

    async def list_risk_flags(self, limit: int = 100) -> list[dict]:
        items = sorted(
            self.risk_flags, key=lambda f: f.get("risk_score", 0), reverse=True
        )
        return items[:limit]

    # ---------- promoted rules (F12) ----------

    async def add_promoted_rule(self, rule: dict):
        async with self._lock:
            self.promoted_rules.append(rule)
            await self._persist()

    async def list_promoted_rules(self, limit: int = 100) -> list[dict]:
        return list(reversed(self.promoted_rules))[:limit]

    async def clear_regulation_data(self):
        async with self._lock:
            self.settlements.clear()
            self.leads.clear()
            self.risk_flags.clear()
            self.promoted_rules.clear()
            await self._persist()


_store: StoreProtocol | None = None


def get_store() -> StoreProtocol:
    """Return the process-wide store, typed as the interface.

    Callers depend on ``StoreProtocol``, not ``AuditStore`` — so swapping in a
    ``PostgresStore`` (STORE_BACKEND=postgres) is a one-line change here.
    """
    global _store
    if _store is None:
        from app.config import settings
        _store = AuditStore(getattr(settings, "audit_store_path", "audit_store.json"))
    return _store
