"""Relationship graph + multi-hop queries (演进方案 §3.6 / P5).

Per the infra choice (PG + Redis, no Neo4j), the graph lives in Postgres and
multi-hop traversal uses a **recursive CTE** — the doc's own caveat for this
scale. Edges are materialized from settlements:

  (doctor)-[works_at]->(org)        (doctor)-[prescribes]->(drug)
  (org)-[shared_doctor]-(org)       weight = #doctors practicing at both

The org↔org shared-doctor graph powers转诊链/回流网络 detection: a doctor at
multiple orgs is a classic patient-steering signal, and recursive reachability
surfaces multi-hop referral chains A→B→C.

`build_edges` is pure (store-agnostic). On postgres the CTE runs in the DB; an
in-memory BFS gives the same answer for the JSON/demo backend.
"""
from __future__ import annotations

from collections import deque
from itertools import combinations

from sqlalchemy import Column, Float, Integer, MetaData, String, Table, delete
from sqlalchemy import text as sqltext
from sqlalchemy.dialects.postgresql import ARRAY

_md = MetaData()
graph_edges = Table(
    "graph_edges", _md,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("src_type", String),
    Column("src_id", String, index=True),
    Column("dst_type", String),
    Column("dst_id", String),
    Column("rel", String, index=True),
    Column("weight", Float, default=1.0),
)


def build_edges(claims: list[dict]) -> list[dict]:
    """Materialize graph edges from claim rows (pure)."""
    doctor_orgs: dict[str, set[str]] = {}
    edges: list[dict] = []
    seen_wa: set[tuple] = set()
    seen_pr: set[tuple] = set()

    for c in claims:
        org, doc, drug = c.get("org_id"), c.get("doctor_id"), c.get("drug_name")
        if org and doc:
            doctor_orgs.setdefault(doc, set()).add(org)
            if (doc, org) not in seen_wa:
                seen_wa.add((doc, org))
                edges.append(dict(src_type="doctor", src_id=doc, dst_type="org",
                                  dst_id=org, rel="works_at", weight=1.0))
        if doc and drug:
            if (doc, drug) not in seen_pr:
                seen_pr.add((doc, drug))
                edges.append(dict(src_type="doctor", src_id=doc, dst_type="drug",
                                  dst_id=drug, rel="prescribes", weight=1.0))

    # org ↔ org shared-doctor edges (both directions for traversal)
    pair_w: dict[tuple, int] = {}
    for orgs in doctor_orgs.values():
        for o1, o2 in combinations(sorted(orgs), 2):
            pair_w[(o1, o2)] = pair_w.get((o1, o2), 0) + 1
    for (o1, o2), w in pair_w.items():
        edges.append(dict(src_type="org", src_id=o1, dst_type="org", dst_id=o2,
                          rel="shared_doctor", weight=float(w)))
        edges.append(dict(src_type="org", src_id=o2, dst_type="org", dst_id=o1,
                          rel="shared_doctor", weight=float(w)))
    return edges


def referral_chains_memory(
    edges: list[dict], start: str, max_hops: int = 3
) -> list[dict]:
    """In-memory BFS equivalent of the recursive CTE (JSON/demo backend)."""
    adj: dict[str, list[str]] = {}
    for e in edges:
        if e["rel"] == "shared_doctor":
            adj.setdefault(e["src_id"], []).append(e["dst_id"])
    out: list[dict] = []
    seen = {start}
    dq = deque([(start, 0, [start])])
    while dq:
        node, depth, path = dq.popleft()
        if depth >= max_hops:
            continue
        for nb in adj.get(node, []):
            if nb in path:
                continue
            if nb not in seen:
                seen.add(nb)
                out.append({"org": nb, "hops": depth + 1, "path": path + [nb]})
            dq.append((nb, depth + 1, path + [nb]))
    return sorted(out, key=lambda x: x["hops"])


def _engine():
    from app.services.storage import postgres_store as pg

    if pg._engine is None:  # noqa: SLF001
        raise RuntimeError("graph CTE needs STORE_BACKEND=postgres")
    return pg._engine


async def ensure_schema() -> None:
    async with _engine().begin() as conn:
        await conn.run_sync(_md.create_all)


class GraphStore:
    async def materialize(self, edges: list[dict]) -> None:
        async with _engine().begin() as conn:
            await conn.execute(delete(graph_edges))
            if edges:
                await conn.execute(graph_edges.insert(), edges)

    async def referral_chains(self, start: str, max_hops: int = 3) -> list[dict]:
        """Orgs reachable from `start` within max_hops via shared doctors, with
        the chain path — a single recursive CTE (转诊链/回流网络)."""
        sql = sqltext(
            """
            WITH RECURSIVE reach(dst, depth, path) AS (
                SELECT dst_id, 1, ARRAY[src_id, dst_id]
                FROM graph_edges
                WHERE rel = 'shared_doctor' AND src_id = :start
              UNION ALL
                SELECT e.dst_id, r.depth + 1, r.path || e.dst_id
                FROM reach r
                JOIN graph_edges e
                  ON e.src_id = r.dst AND e.rel = 'shared_doctor'
                WHERE r.depth < :mh AND NOT (e.dst_id = ANY(r.path))
            )
            SELECT DISTINCT ON (dst) dst, depth, path
            FROM reach
            ORDER BY dst, depth
"""
        ).bindparams(start=start, mh=max_hops)
        async with _engine().connect() as conn:
            rows = await conn.execute(sql)
            chains = [
                {"org": r.dst, "hops": int(r.depth), "path": list(r.path)}
                for r in rows
            ]
        return sorted(chains, key=lambda x: (x["hops"], x["org"]))

    async def ego(self, node: str, max_hops: int = 2) -> dict:
        """Subgraph (nodes+edges) within max_hops of a node — for visualization."""
        reach = await self.referral_chains(node, max_hops)
        nodes = {node} | {r["org"] for r in reach}
        return {"center": node, "nodes": sorted(nodes), "reachable": reach}
