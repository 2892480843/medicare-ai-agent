"""Aggregate statistics for the monitoring dashboard (F8)."""
from fastapi import APIRouter, Depends, HTTPException, Request

from app.api.deps import get_query_service
from app.core.auth import User, require_role
from app.services.cqrs.queries import QueryService
from app.services.seed import clear_all, seed_from_golden
from app.services.storage.store import get_store

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/similar/{case_id}")
async def similar_cases(case_id: str, request: Request, k: int = 3):
    """Top-K 相似历史判例 (P3 监管飞轮)。需 RAG_ENABLED + STORE_BACKEND=postgres。"""
    fw = getattr(request.app.state, "flywheel", None)
    if fw is None:
        raise HTTPException(
            503, "RAG flywheel disabled (set RAG_ENABLED=true + STORE_BACKEND=postgres)"
        )
    audit = await get_store().get_audit(case_id)
    if not audit:
        raise HTTPException(404, "audit not found")
    from app.services.knowledge.flywheel import case_text_from_audit

    text = case_text_from_audit(audit)
    return {
        "case_id": case_id,
        "similar": await fw.retrieve_similar(text, k=k, exclude=case_id),
    }


@router.get("/stats")
async def get_stats(q: QueryService = Depends(get_query_service)) -> dict:
    return await q.dashboard_stats()


@router.get("/regulation-stats")
async def get_regulation_stats(
    q: QueryService = Depends(get_query_service),
) -> dict:
    """Regulation KPIs for the dashboard (F9-F13 aggregated view)."""
    return await q.regulation_stats()


@router.get("/feed")
async def get_feed(
    limit: int = 50, q: QueryService = Depends(get_query_service)
) -> dict:
    """态势看板实时事件流 — 事件总线驱动（P1 升级为 WebSocket 推送）。"""
    return {"events": q.recent_events(limit=limit)}


@router.post("/init-demo")
async def init_demo(_: User = Depends(require_role("admin"))) -> dict:
    """One-click demo initialization: seed audits + settlements + run full pipeline.

    Useful for a fresh start before a demo — populates everything needed to
    show the full product without clicking through multiple pages.
    """
    from app.services.seed import seed_from_golden, seed_settlements
    store = get_store()
    report = {"steps": []}
    # 1) prescription audit seed (no LLM)
    try:
        r = await seed_from_golden(limit=40)
        report["steps"].append({"step": "稽核案例(40条)", "ok": True, "count": r.get("seeded")})
    except Exception as e:
        report["steps"].append({"step": "稽核案例", "ok": False, "error": str(e)[:120]})
    # 2) settlement seed
    try:
        r = await seed_settlements()
        report["steps"].append({"step": "结算数据", "ok": True, "count": r["seeded"]["total_claims"]})
    except Exception as e:
        report["steps"].append({"step": "结算数据", "ok": False, "error": str(e)[:120]})
    # 3) full regulation pipeline
    try:
        claims = await store.list_settlements(limit=100000)
        from app.services.regulation.lead_miner import mine_leads
        from app.services.regulation.fraud_detector import detect_fraud
        from app.services.regulation.drg_auditor import audit_drg
        from app.services.regulation.risk_engine import assess_fund_risk, assess_org_risk
        mined = mine_leads(claims)
        await store.replace_leads([l.model_dump() for l in mined], module="lead_miner")
        fraud = detect_fraud(claims)
        await store.replace_leads([l.model_dump() for l in fraud], module="fraud_detector")
        drg = audit_drg(claims)
        await store.replace_leads([l.model_dump() for l in drg], module="drg_auditor")
        fund = assess_fund_risk(claims)
        orgs = assess_org_risk(claims, [l.model_dump() for l in fraud], [l.model_dump() for l in drg])
        await store.replace_risk_flags(fund["flags"] + orgs["flags"])
        report["steps"].append({"step": "监管全流程", "ok": True,
                                "leads": len(mined) + len(fraud) + len(drg)})
    except Exception as e:
        report["steps"].append({"step": "监管全流程", "ok": False, "error": str(e)[:120]})
    report["ok"] = all(s.get("ok") for s in report["steps"])
    return report


@router.post("/seed")
async def seed_demo(
    limit: int = 40, _: User = Depends(require_role("admin"))
) -> dict:
    """Populate the store with synthetic audit data based on the golden CSV.

    Allows demoing the dashboard / cases without an LLM key. All seeded
    records are tagged with batch_id='seed-demo' so they can be cleaned later.
    """
    if limit < 1 or limit > 100:
        raise HTTPException(400, "limit must be in [1, 100]")
    return await seed_from_golden(limit=limit)


@router.delete("/data")
async def clear_data(_: User = Depends(require_role("admin"))) -> dict:
    """Wipe all stored data. Useful for demo reset."""
    return await clear_all()


@router.get("/audits")
async def list_audits(
    limit: int = 20,
    offset: int = 0,
    batch_id: str | None = None,
    violation_type: str | None = None,
    severity: str | None = None,
    q: QueryService = Depends(get_query_service),
):
    return await q.list_audits(
        limit=limit,
        offset=offset,
        batch_id=batch_id,
        violation_type=violation_type,
        severity=severity,
    )


@router.get("/audits/{case_id}")
async def get_audit(
    case_id: str, q: QueryService = Depends(get_query_service)
):
    audit = await q.get_audit(case_id)
    if not audit:
        raise HTTPException(404, "audit not found")
    return audit
