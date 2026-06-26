"""Regulation API — F9/F10/F11/F12/F13 endpoints under /regulation.

A single router groups all fund-supervision capabilities so the frontend can
hit a coherent surface. Each module writes Leads/RiskFlags into the store.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field

from app.core.auth import User, get_current_user, require_role
from app.core.logger import logger
from app.models.settlement import Lead
from app.services.regulation.anomaly import discover_novel_anomalies, make_rule
from app.services.regulation.iforest import detect_iforest_anomalies
from app.services.regulation.dip_auditor import audit_dip
from app.services.regulation.drg_auditor import audit_drg
from app.services.regulation.fraud_detector import detect_fraud
from app.services.regulation.lead_miner import mine_leads
from app.services.regulation.risk_engine import assess_fund_risk, assess_org_risk
from app.services.seed import seed_settlements
from app.services.storage.store import get_store

# router-level auth: every F9-F13 endpoint requires a valid user when
# AUTH_ENABLED (no-op otherwise)
router = APIRouter(
    prefix="/regulation",
    tags=["regulation"],
    dependencies=[Depends(get_current_user)],
)


@router.post("/detect-all")
async def detect_all():
    """统一检测器契约 (P4 §3.5): 跑注册表里的全部 Detector，合并线索入库。

    新增检测规则 = 注册一个 Detector 类或追加一条 config/DB 规则（F12），
    本端点无需改动。走 StoreProtocol，JSON / Postgres 后端通用。
    """
    from collections import Counter

    from app.services.regulation.contract import default_registry, run_detectors

    store = get_store()
    claims = await store.list_settlements(limit=100000)
    if not claims:
        raise HTTPException(400, "暂无结算数据，请先 POST /regulation/seed")
    leads = await run_detectors(claims)
    await store.replace_leads([l.model_dump() for l in leads])
    return {
        "detectors": default_registry.names,
        "leads": len(leads),
        "by_type": dict(Counter(l.lead_type for l in leads)),
    }


@router.get("/graph/referral")
async def graph_referral(org: str, hops: int = 3):
    """转诊/回流网络 (P5 §3.6)：从某机构出发，N 跳内经「共享医生」可达的机构链。

    Postgres 后端走递归 CTE（DB 内多跳）；JSON 后端走等价的内存 BFS。
    """
    from app.config import settings as _s
    from app.services.regulation.graph import build_edges, referral_chains_memory

    store = get_store()
    claims = await store.list_settlements(limit=100000)
    if not claims:
        raise HTTPException(400, "暂无结算数据，请先 POST /regulation/seed")
    edges = build_edges(claims)
    if (_s.store_backend or "").lower() == "postgres":
        from app.services.regulation.graph import GraphStore, ensure_schema

        await ensure_schema()
        gs = GraphStore()
        await gs.materialize(edges)
        chains = await gs.referral_chains(org, hops)
        engine = "pg_recursive_cte"
    else:
        chains = referral_chains_memory(edges, org, hops)
        engine = "in_memory_bfs"
    return {
        "start": org, "max_hops": hops, "engine": engine,
        "edges_total": len(edges), "reachable": chains,
    }


async def _ensure_settlements() -> list[dict]:
    claims = await get_store().list_settlements(limit=100000)
    if not claims:
        raise HTTPException(
            400,
            "暂无结算数据。请先调用 POST /regulation/seed 生成演示结算数据。",
        )
    return claims


# ---------------- shared ----------------

@router.post("/seed")
async def seed_regulation_data(
    _: User = Depends(require_role("admin")),
) -> dict:
    """Generate synthetic settlement data (F9-F13 basis). Idempotent."""
    r = await seed_settlements()
    return {"seeded": True, "summary": r["seeded"]}


@router.post("/settlements/import")
async def import_settlements(
    file: UploadFile = File(...),
    replace: bool = Query(True, description="True=替换现有(默认，用真实数据顶替合成) | False=追加"),
    _: User = Depends(require_role("admin")),
) -> dict:
    """导入真实/脱敏结算 CSV → 监管层(线索/欺诈/DRG/DIP/风险)即跑在真实数据上。

    容忍中文表头别名；最少需「结算单号/机构编码/总费用」可识别，其余字段缺失自动兜底。
    校验失败的行被跳过并回报，不中断整体导入。字段说明见 测试数据/结算样例_真实格式.csv。
    """
    from app.services.settlement.importer import parse_settlements_csv

    raw = (await file.read()).decode("utf-8-sig", errors="replace")  # utf-8-sig 兼容 Excel BOM
    settlements, errors = parse_settlements_csv(raw)
    if not settlements:
        raise HTTPException(400, {"message": "未解析到有效结算记录", "errors": errors[:20]})

    store = get_store()
    if replace:
        await store.set_settlements(settlements, source="import")
    else:
        existing = await store.list_settlements(limit=1_000_000)
        await store.set_settlements(existing + settlements, source="import")
    logger.info(f"[import] {len(settlements)} settlements (replace={replace}), {len(errors)} skipped")
    return {
        "imported": len(settlements),
        "skipped": len(errors),
        "errors": errors[:20],
        "mode": "replace" if replace else "append",
        "next": "调用 /regulation/detect-all 或各 /regulation/*/audit 在真实数据上跑监管",
    }


class ManualSettlementsBody(BaseModel):
    """手动录入结算记录的请求体。每条最少需「总费用(total_cost_cny)」，其余兜底。"""
    records: list[dict] = Field(default_factory=list)
    replace: bool = False  # 默认追加：手动逐条录入通常是往现有数据里加


@router.post("/settlements/manual")
async def add_manual_settlements(
    body: ManualSettlementsBody,
    _: User = Depends(require_role("admin")),
) -> dict:
    """手动录入结算记录 → 监管层即跑在你录入的数据上（线索/欺诈/DRG/DIP/风险）。

    前端「数据接入 · 手动录入」表单逐条提交累积的结算清单走这里。复用 CSV 导入
    同一套字段兜底与校验：每条最少需总费用，机构/科室/诊断/药品等缺失自动补默认值。
    校验失败的条目被跳过并回报，不中断整批。
    """
    from app.services.settlement.importer import build_settlements_from_records

    if not body.records:
        raise HTTPException(400, "未提交任何结算记录")
    settlements, errors = build_settlements_from_records(body.records)
    if not settlements:
        raise HTTPException(400, {"message": "未解析到有效结算记录", "errors": errors[:20]})

    store = get_store()
    if body.replace:
        await store.set_settlements(settlements, source="manual")
    else:
        existing = await store.list_settlements(limit=1_000_000)
        await store.set_settlements(existing + settlements, source="manual")
    logger.info(f"[manual] {len(settlements)} settlements (replace={body.replace}), {len(errors)} skipped")
    return {
        "imported": len(settlements),
        "skipped": len(errors),
        "errors": errors[:20],
        "mode": "replace" if body.replace else "append",
        "total": await store.claims_count(),
    }


@router.get("/settlements")
async def list_settlements(
    org_id: str | None = None,
    visit_type: str | None = None,
    limit: int = Query(200, le=2000),
) -> dict:
    store = get_store()
    items = await store.list_settlements(org_id=org_id, visit_type=visit_type, limit=limit)
    return {"items": items, "total": len(items)}


@router.get("/overview")
async def overview() -> dict:
    """Quick counts for the regulation landing strip."""
    store = get_store()
    claims = await store.list_settlements(limit=100000)
    from collections import Counter
    planted = Counter(c["fraud_tag"] for c in claims if c.get("fraud_tag") and c["fraud_tag"] != "none")
    org_counter = Counter(c["org_name"] for c in claims)
    return {
        "claims_total": len(claims),
        "data_source": getattr(store, "settlement_source", "demo") if claims else None,
        "planted_anomalies": dict(planted),
        "top_orgs": org_counter.most_common(5),
        "leads_total": len(await store.list_leads(limit=10000)),
        "risk_flags_total": len(await store.list_risk_flags(limit=10000)),
    }


# ---------------- F9 lead mining ----------------

@router.post("/leads/mine")
async def run_lead_mining() -> dict:
    """Run all F9 lead miners over current settlement data."""
    claims = await _ensure_settlements()
    leads = mine_leads(claims)
    store = get_store()
    await store.replace_leads(
        [l.model_dump() for l in leads], module="lead_miner"
    )
    logger.info(f"[F9] mined {len(leads)} leads")
    return {
        "mined": len(leads),
        "high": sum(1 for l in leads if l.severity == "high"),
        "medium": sum(1 for l in leads if l.severity == "medium"),
        "leads": [l.model_dump() for l in leads[:20]],
    }


@router.get("/leads")
async def list_leads(
    module: str | None = None,
    lead_type: str | None = None,
    min_score: float = 0.0,
    limit: int = Query(100, le=500),
) -> dict:
    store = get_store()
    items = await store.list_leads(
        module=module, lead_type=lead_type, min_score=min_score, limit=limit
    )
    return {"items": items, "total": len(items)}


# ---------------- F10 fraud detection ----------------

@router.post("/fraud/scan")
async def run_fraud_scan() -> dict:
    """Run all F10 fraud detectors over current settlement data."""
    claims = await _ensure_settlements()
    leads = detect_fraud(claims)
    store = get_store()
    await store.replace_leads(
        [l.model_dump() for l in leads], module="fraud_detector"
    )
    logger.info(f"[F10] detected {len(leads)} fraud leads")
    return {
        "detected": len(leads),
        "high": sum(1 for l in leads if l.severity == "high"),
        "patterns": [l.lead_type for l in leads],
        "leads": [l.model_dump() for l in leads[:20]],
    }


@router.get("/fraud")
async def list_fraud(limit: int = Query(100, le=500)) -> dict:
    store = get_store()
    items = await store.list_leads(module="fraud_detector", limit=limit)
    return {"items": items, "total": len(items)}


# ---------------- F11 DRG/DIP auditing ----------------

@router.post("/drg/audit")
async def run_drg_audit() -> dict:
    """Run F11 DRG/DIP compliance audit over current settlement data."""
    claims = await _ensure_settlements()
    leads = audit_drg(claims)
    store = get_store()
    await store.replace_leads(
        [l.model_dump() for l in leads], module="drg_auditor"
    )
    logger.info(f"[F11] detected {len(leads)} DRG issues")
    return {
        "detected": len(leads),
        "high": sum(1 for l in leads if l.severity == "high"),
        "issues": [l.lead_type for l in leads],
        "leads": [l.model_dump() for l in leads[:20]],
    }


@router.post("/dip/audit")
async def run_dip_audit() -> dict:
    """Run F11(DIP) 病种分值付费监管 over current settlement data."""
    claims = await _ensure_settlements()
    leads = audit_dip(claims)
    store = get_store()
    await store.replace_leads(
        [l.model_dump() for l in leads], module="dip_auditor"
    )
    logger.info(f"[F11/DIP] detected {len(leads)} DIP issues")
    return {
        "detected": len(leads),
        "high": sum(1 for l in leads if l.severity == "high"),
        "issues": [l.lead_type for l in leads],
        "leads": [l.model_dump() for l in leads[:20]],
    }


@router.get("/drg")
async def list_drg(limit: int = Query(100, le=500)) -> dict:
    store = get_store()
    items = await store.list_leads(module="drg_auditor", limit=limit)
    return {"items": items, "total": len(items)}


@router.get("/drg/health")
async def drg_health() -> dict:
    """Org-level DRG health scores (lower CMI-deviation = healthier)."""
    claims = await _ensure_settlements()
    from collections import defaultdict
    by_org: dict[str, list[dict]] = defaultdict(list)
    for c in claims:
        if c.get("visit_type") == "inpatient":
            by_org[c.get("org_id", "?")].append(c)
    from app.services.regulation.stats_utils import mean as _mean, percentile as _pct
    org_cmi = {}
    for org, items in by_org.items():
        weights = [i.get("drg_weight") or 0 for i in items if i.get("drg_weight")]
        org_cmi[org] = _mean(weights) if weights else 0.0
    cmi_vals = list(org_cmi.values())
    overall = _mean(cmi_vals) if cmi_vals else 0.0
    rows = []
    for org, items in by_org.items():
        cmi = org_cmi.get(org, 0.0)
        spend = sum(i.get("insurance_paid_cny", 0) for i in items)
        # health = 100 - deviation penalty
        dev = abs(cmi - overall) / max(overall, 0.01) * 100
        health = round(max(0.0, 100 - dev), 1)
        rows.append({
            "org_id": org,
            "org_name": items[0].get("org_name", org),
            "inpatient_cases": len(items),
            "cmi": round(cmi, 3),
            "insurance_paid_cny": round(spend, 2),
            "health_score": health,
        })
    rows.sort(key=lambda r: r["health_score"])
    return {"overall_cmi": round(overall, 3), "orgs": rows}


# ---------------- F13 fund risk surveillance ----------------

@router.post("/risk/assess")
async def run_risk_assessment() -> dict:
    """Compute fund + org risk and store RiskFlags (F13)."""
    claims = await _ensure_settlements()
    fund = assess_fund_risk(claims)
    # use latest fraud/drg leads (already scanned) for org cards if present
    store = get_store()
    fraud_leads = await store.list_leads(module="fraud_detector", limit=500)
    drg_leads = await store.list_leads(module="drg_auditor", limit=500)
    orgs = assess_org_risk(claims, fraud_leads, drg_leads)

    flags = fund["flags"] + orgs["flags"]
    await store.replace_risk_flags(flags)
    logger.info(f"[F13] assessed risk: {len(flags)} flags")
    return {"fund": fund, "orgs": orgs["cards"], "flags_total": len(flags)}


@router.get("/risk/fund")
async def fund_risk() -> dict:
    claims = await _ensure_settlements()
    return assess_fund_risk(claims)


@router.get("/risk/orgs")
async def org_risk() -> dict:
    claims = await _ensure_settlements()
    store = get_store()
    fraud_leads = await store.list_leads(module="fraud_detector", limit=500)
    drg_leads = await store.list_leads(module="drg_auditor", limit=500)
    res = assess_org_risk(claims, fraud_leads, drg_leads)
    return {"cards": res["cards"]}


@router.get("/risk/flags")
async def list_risk_flags(limit: int = Query(100, le=500)) -> dict:
    store = get_store()
    items = await store.list_risk_flags(limit=limit)
    return {"items": items, "total": len(items)}


# ---------------- profiles (机构/医生风险画像) ----------------

@router.get("/profiles/orgs")
async def org_profiles() -> dict:
    """Multi-dimensional risk profile per org (for radar chart)."""
    from collections import defaultdict
    claims = await _ensure_settlements()
    store = get_store()
    leads = await store.list_leads(limit=2000)

    # aggregate claims per org
    org_claims: dict[str, list[dict]] = defaultdict(list)
    for c in claims:
        org_claims[c.get("org_id", "?")].append(c)

    # lead risk per org by category
    org_cat_score: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for l in leads:
        org = l.get("org_id")
        if org:
            # map lead_type → radar dimension
            lt = l.get("lead_type", "")
            if "swap" in lt or "inflat" in lt:
                dim = "费用违规"
            elif "split" in lt or "bed" in lt or "referral" in lt:
                dim = "骗保行为"
            elif "upcod" in lt or "low_bar" in lt or "skim" in lt:
                dim = "DRG违规"
            else:
                dim = "异常线索"
            org_cat_score[org][dim] = max(org_cat_score[org][dim], l.get("risk_score", 0))

    profiles = []
    for org, items in org_claims.items():
        spend = sum(i.get("insurance_paid_cny", 0) for i in items)
        spend_p = min(100, spend / 50000 * 100)  # normalize spend to 0-100
        cat = org_cat_score.get(org, {})
        profiles.append({
            "org_id": org,
            "org_name": items[0].get("org_name", org),
            "claim_count": len(items),
            "insurance_paid_cny": round(spend, 2),
            "radar": [
                {"dim": "费用违规", "score": round(cat.get("费用违规", 0), 1)},
                {"dim": "骗保行为", "score": round(cat.get("骗保行为", 0), 1)},
                {"dim": "DRG违规", "score": round(cat.get("DRG违规", 0), 1)},
                {"dim": "异常线索", "score": round(cat.get("异常线索", 0), 1)},
                {"dim": "支出规模", "score": round(spend_p, 1)},
            ],
            "lead_count": sum(1 for l in leads if l.get("org_id") == org),
        })
    profiles.sort(key=lambda p: -max((r["score"] for r in p["radar"]), default=0))
    return {"profiles": profiles}


@router.get("/profiles/doctors")
async def doctor_profiles() -> dict:
    """Top doctors by prescription volume + associated risk."""
    from collections import defaultdict
    claims = await _ensure_settlements()
    store = get_store()
    leads = await store.list_leads(limit=2000)

    doc_stats: dict[str, dict] = defaultdict(lambda: {
        "doctor_name": "", "org_name": "", "claim_count": 0,
        "drug_count": 0, "top_drugs": {}, "insurance_paid_cny": 0.0,
    })
    for c in claims:
        doc = c.get("doctor_id", "?")
        s = doc_stats[doc]
        s["doctor_name"] = c.get("doctor_name", doc)
        s["org_name"] = c.get("org_name", "")
        s["claim_count"] += 1
        s["insurance_paid_cny"] += c.get("insurance_paid_cny", 0) or 0
        drug = c.get("drug_name", "?")
        s["top_drugs"][drug] = s["top_drugs"].get(drug, 0) + 1
        s["drug_count"] = len(s["top_drugs"])

    rows = []
    for doc, s in doc_stats.items():
        lead_score = max(
            (l.get("risk_score", 0) for l in leads if l.get("doctor_id") == doc),
            default=0,
        )
        top = sorted(s["top_drugs"].items(), key=lambda kv: -kv[1])[:3]
        rows.append({
            "doctor_id": doc,
            "doctor_name": s["doctor_name"],
            "org_name": s["org_name"],
            "claim_count": s["claim_count"],
            "drug_count": s["drug_count"],
            "insurance_paid_cny": round(s["insurance_paid_cny"], 2),
            "lead_risk_score": round(lead_score, 1),
            "top_drugs": [{"drug": d, "count": n} for d, n in top],
        })
    rows.sort(key=lambda r: -r["lead_risk_score"] or -r["claim_count"])
    return {"doctors": rows[:30]}


# ---------------- fraud relationship graph ----------------

@router.get("/graph/fraud-network")
async def fraud_network(
    min_risk: float = 30.0, max_nodes: int = Query(40, le=80),
) -> dict:
    """Build an org→doctor→drug relationship graph restricted to high-risk
    leads, for the network-graph visualization. Nodes carry risk scores."""
    from collections import defaultdict
    store = get_store()
    claims = await store.list_settlements(limit=100000)
    leads = await store.list_leads(limit=2000)

    # focus on risky leads
    risky = [l for l in leads if (l.get("risk_score", 0) >= min_risk)]
    if not risky:
        return {"nodes": [], "edges": [], "note": "无足够风险线索，请先运行扫描"}

    risky_orgs = {l.get("org_id") for l in risky if l.get("org_id")}
    risky_doctors = {l.get("doctor_id") for l in risky if l.get("doctor_id")}

    nodes: list[dict] = []
    edges: list[dict] = []
    seen_nodes: set[str] = set()

    def add_node(nid: str, label: str, ntype: str, risk: float = 0, meta: dict | None = None):
        if nid in seen_nodes:
            # bump risk if higher
            for n in nodes:
                if n["id"] == nid:
                    n["risk"] = max(n["risk"], risk)
            return
        seen_nodes.add(nid)
        nodes.append({"id": nid, "label": label, "type": ntype, "risk": round(risk, 1), "meta": meta or {}})

    def add_edge(src: str, tgt: str, weight: float = 1, etype: str = "link"):
        # dedup edges, keep max weight
        for e in edges:
            if e["source"] == src and e["target"] == tgt:
                e["weight"] = max(e["weight"], weight)
                return
        edges.append({"source": src, "target": tgt, "weight": round(weight, 1), "type": etype})

    # org nodes
    org_risk = defaultdict(float)
    for l in risky:
        if l.get("org_id"):
            org_risk[l["org_id"]] = max(org_risk[l["org_id"]], l.get("risk_score", 0))
    org_name_map = {c.get("org_id"): c.get("org_name") for c in claims}
    for org in risky_orgs:
        add_node(f"org-{org}", org_name_map.get(org, org), "org", org_risk[org])

    # doctor nodes + org→doctor edges
    doc_name_map = {c.get("doctor_id"): (c.get("doctor_name"), c.get("org_id")) for c in claims}

    # If few doctors are flagged directly, include high-volume doctors from
    # risky orgs so the network actually shows the org→doctor→drug structure.
    org_doc_count: dict = defaultdict(lambda: defaultdict(int))
    for c in claims:
        if c.get("org_id") in risky_orgs:
            org_doc_count[c["org_id"]][c.get("doctor_id", "?")] += 1
    for org, docs in org_doc_count.items():
        for doc, _n in sorted(docs.items(), key=lambda kv: -kv[1])[:4]:
            risky_doctors.add(doc)

    for doc in risky_doctors:
        name, org = doc_name_map.get(doc, (doc, None))
        d_risk = max((l.get("risk_score", 0) for l in risky if l.get("doctor_id") == doc), default=0)
        add_node(f"doc-{doc}", name, "doctor", d_risk)
        if org and f"org-{org}" in seen_nodes:
            add_edge(f"org-{org}", f"doc-{doc}", d_risk, "employs")

    # drug nodes linked to doctors (top drugs of risky doctors)
    doc_drug: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for c in claims:
        if c.get("doctor_id") in risky_doctors:
            doc_drug[c["doctor_id"]][c.get("drug_name", "?")] += 1

    drug_count = 0
    for doc, drugs in doc_drug.items():
        for drug, n in sorted(drugs.items(), key=lambda kv: -kv[1])[:2]:
            did = f"drug-{drug}"
            add_node(did, drug, "drug", min(100, n * 15), {"prescriptions": n})
            add_edge(f"doc-{doc}", did, float(n), "prescribes")
            drug_count += 1

    # cap nodes (keep highest risk)
    if len(nodes) > max_nodes:
        nodes.sort(key=lambda n: -n["risk"])
        keep = {n["id"] for n in nodes[:max_nodes]}
        nodes = [n for n in nodes if n["id"] in keep]
        edges = [e for e in edges if e["source"] in keep and e["target"] in keep]

    return {"nodes": nodes, "edges": edges, "summary": {
        "orgs": sum(1 for n in nodes if n["type"] == "org"),
        "doctors": sum(1 for n in nodes if n["type"] == "doctor"),
        "drugs": sum(1 for n in nodes if n["type"] == "drug"),
        "edges": len(edges),
    }}


# ---------------- heatmap + alert feed ----------------

# Map each org to a synthetic district (for the regional heatmap).
_ORG_DISTRICT = {
    "ORG-01": "城东区", "ORG-02": "城西区", "ORG-03": "城南区",
    "ORG-04": "城北区", "ORG-05": "中区", "ORG-06": "南区",
    "ORG-07": "东区", "ORG-08": "郊区",
}


@router.get("/heatmap/districts")
async def district_heatmap() -> dict:
    """Aggregate risk per district (synthetic) for the regional heatmap."""
    from collections import defaultdict
    store = get_store()
    claims = await store.list_settlements(limit=100000)
    leads = await store.list_leads(limit=2000)
    flags = await store.list_risk_flags(limit=500)

    if not claims:
        return {"districts": [], "note": "无数据"}

    dist_spend: dict[str, float] = defaultdict(float)
    dist_claims: dict[str, int] = defaultdict(int)
    for c in claims:
        d = _ORG_DISTRICT.get(c.get("org_id"), "其它")
        dist_spend[d] += c.get("insurance_paid_cny", 0) or 0
        dist_claims[d] += 1

    dist_lead: dict[str, float] = defaultdict(float)
    for l in leads:
        d = _ORG_DISTRICT.get(l.get("org_id"), "其它")
        dist_lead[d] = max(dist_lead[d], l.get("risk_score", 0))

    rows = []
    for d in _ORG_DISTRICT.values():
        if d not in dist_spend:
            continue
        # composite risk: lead risk + spend share
        spend_score = min(60, dist_spend[d] / 100000 * 60)
        risk = round(min(100, dist_lead[d] * 0.5 + spend_score), 1)
        level = "red" if risk >= 60 else ("yellow" if risk >= 35 else "blue")
        rows.append({
            "district": d,
            "claims": dist_claims[d],
            "insurance_paid_cny": round(dist_spend[d], 2),
            "max_lead_score": round(dist_lead[d], 1),
            "risk_score": risk,
            "level": level,
        })
    rows.sort(key=lambda r: -r["risk_score"])
    return {"districts": rows}


@router.get("/alerts/feed")
async def alert_feed(limit: int = Query(30, le=200)) -> dict:
    """Recent risk events (leads + flags) as a timeline feed."""
    store = get_store()
    leads = await store.list_leads(limit=500)
    flags = await store.list_risk_flags(limit=200)

    events: list[dict] = []
    for l in leads:
        sev = l.get("severity", "low")
        events.append({
            "id": l.get("id"),
            "ts": l.get("detected_at") or "",
            "kind": "lead",
            "level": "red" if sev == "high" else ("yellow" if sev == "medium" else "blue"),
            "title": f"{l.get('lead_type','')} · {l.get('org_name','') or l.get('doctor_name','')}",
            "desc": l.get("description", "")[:100],
            "score": l.get("risk_score", 0),
        })
    for f in flags:
        events.append({
            "id": f.get("id"),
            "ts": f.get("detected_at") or "",
            "kind": "risk_flag",
            "level": f.get("level", "blue"),
            "title": f"{f.get('metric_name','')} · {f.get('target_name','')}",
            "desc": f.get("description", "")[:100],
            "score": f.get("risk_score", 0),
        })
    events.sort(key=lambda e: (e["ts"], e["score"]), reverse=True)
    return {"events": events[:limit], "total": len(events)}


# ---------------- F12 anomaly self-evolution ----------------

@router.post("/anomalies/discover")
async def discover_anomalies(method: str = "iforest") -> dict:
    """Surface novel anomaly patterns (F12) not explained by known rules.

    method=iforest (default): unsupervised Isolation Forest over multi-dim claim
    features — recovers patterns the rule detectors miss (e.g. 虚记多记). On the
    20-region eval it lifts anomaly recall 6%→50% vs the legacy z-score method.
    method=zscore: legacy single-feature spend outlier.
    """
    claims = await _ensure_settlements()
    leads = (
        discover_novel_anomalies(claims) if method == "zscore"
        else detect_iforest_anomalies(claims)
    )
    store = get_store()
    await store.replace_leads(
        [l.model_dump() for l in leads], module="anomaly"
    )
    logger.info(f"[F12] discovered {len(leads)} novel anomalies (method={method})")
    return {
        "discovered": len(leads), "method": method,
        "leads": [l.model_dump() for l in leads[:20]],
    }


@router.post("/rules/promote")
async def promote_rule(
    lead_type: str = "novel_pattern",
    org_id: str | None = None,
    drug: str | None = None,
    description: str = "",
    threshold: float = 2.0,
) -> dict:
    """Confirm a novel anomaly and promote it to a monitoring rule (F12)."""
    rule = make_rule(
        lead_type, org_id, drug,
        description or f"机构级{drug or ''}支出离群监控",
        {"z_score_min": threshold},
    )
    store = get_store()
    await store.add_promoted_rule(rule)
    logger.info(f"[F12] promoted rule {rule['id']}")
    return {"promoted": True, "rule": rule}


@router.get("/rules")
async def list_rules(limit: int = Query(100, le=500)) -> dict:
    store = get_store()
    items = await store.list_promoted_rules(limit=limit)
    return {"items": items, "total": len(items)}


# ---------------- F14 full-pipeline (事前/事中/事后) ----------------

@router.post("/pipeline/run-all")
async def run_full_pipeline() -> dict:
    """One-shot: run F9 mining + F10 fraud + F11 DRG + F13 risk (F14 闭环).

    Returns a stage-by-stage summary so the frontend can render the
    before/during/after monitoring loop.
    """
    claims = await _ensure_settlements()
    store = get_store()

    # 事中: mine leads + fraud + DRG
    mined = mine_leads(claims)
    await store.replace_leads([l.model_dump() for l in mined], module="lead_miner")
    fraud = detect_fraud(claims)
    await store.replace_leads([l.model_dump() for l in fraud], module="fraud_detector")
    drg = audit_drg(claims)
    await store.replace_leads([l.model_dump() for l in drg], module="drg_auditor")

    # 事后: risk
    fund = assess_fund_risk(claims)
    orgs = assess_org_risk(claims, [l.model_dump() for l in fraud], [l.model_dump() for l in drg])
    flags = fund["flags"] + orgs["flags"]
    await store.replace_risk_flags(flags)

    summary = {
        "claims_total": len(claims),
        "stages": {
            "proactive_mining": {"leads": len(mined), "label": "事前·线索挖掘"},
            "concurrent_audit": {
                "fraud_leads": len(fraud),
                "drg_issues": len(drg),
                "label": "事中·稽核拦截",
            },
            "post_risk": {
                "fund_level": fund["fund_level"],
                "red_yellow_orgs": sum(1 for c in orgs["cards"] if c["level"] in ("red", "yellow")),
                "risk_flags": len(flags),
                "label": "事后·风险研判",
            },
        },
        "fund_solvency_months": fund["solvency_months"],
        "total_estimated_exposure_cny": round(
            sum(l.get("estimated_amount_cny", 0) or 0
                for l in (await store.list_leads(limit=10000)))
            + sum(c.get("insurance_paid_cny", 0) for c in claims
                  if c.get("fraud_tag") and c["fraud_tag"] != "none"), 2
        ),
    }
    logger.info(
        f"[F14] pipeline done: leads={len(mined)} fraud={len(fraud)} "
        f"drg={len(drg)} flags={len(flags)}"
    )
    return summary


@router.get("/fraud/accuracy")
async def fraud_accuracy() -> dict:
    """How many planted fraud cases were caught (eval)."""
    claims = await _ensure_settlements()
    leads = detect_fraud(claims)
    # planted cases = claims with fraud_tag in fraud categories
    fraud_tags = {
        "swap_high_value_drug", "inflated_frequency",
        "split_hospitalization", "bed_renting", "referral_kickback",
    }
    planted_claims = [c for c in claims if c.get("fraud_tag") in fraud_tags]
    planted_orgs = {c["org_id"] for c in planted_claims}
    caught_orgs = {l.org_id for l in leads if l.org_id}
    hit_orgs = planted_orgs & caught_orgs
    recall = len(hit_orgs) / len(planted_orgs) if planted_orgs else 0.0
    return {
        "planted_cases": len(planted_claims),
        "planted_orgs": len(planted_orgs),
        "caught_orgs": len(hit_orgs),
        "org_level_recall": round(recall, 3),
        "detected_patterns": sorted({l.lead_type for l in leads}),
    }
