"""Conversational audit copilot — natural-language Q&A over regulation data.

Instead of making the auditor navigate dashboards, they can ask things like:
  "康民医院最近有什么骗保线索？"
  "哪些医生开阿奇霉素最多？"
  "基金可支付月数是多少？"

The copilot builds a compact data context from the store (overview, top leads,
org cards, stats), feeds it to the LLM with the question, and streams the
answer. Grounding in real data prevents hallucination.
"""
from __future__ import annotations

import json
from typing import AsyncIterator

from app.core.logger import logger
from app.services.regulation.fraud_detector import detect_fraud
from app.services.regulation.lead_miner import mine_leads
from app.services.regulation.risk_engine import assess_fund_risk, assess_org_risk
from app.services.storage.store import get_store
from app.utils.llm import _get_client
from app.config import settings

_SYSTEM = """你是「循证明鉴」的医保基金监管稽核助手。基于下方提供的【监管数据】回答用户问题。

要求：
1. 只依据【监管数据】作答，数字必须来自其中，禁止编造
2. 涉及具体机构/医生/药品时，引用其风险分、违规类型等具体指标
3. 回答简洁专业，用要点列表
4. 数据不足时如实说明"当前数据中未检索到相关信息"
5. 若用户问的是某条线索的处置建议，给出可操作建议
6. 用中文回答
7. 排版约束：绝对不要使用 ** 或 __ 之类的 markdown 加粗/斜体符号，也不要用 # 标题符。
   需要强调时直接用文字（如「重点：」），列表用「- 」开头即可。最终呈现是纯文本+列表。
"""


async def build_data_context() -> str:
    """Summarize current store data into a compact context string for the LLM."""
    store = get_store()
    claims = await store.list_settlements(limit=100000)

    if not claims:
        return "【监管数据】暂无结算数据。请先生成结算数据。"

    # overview
    from collections import Counter
    org_paid: dict[str, float] = {}
    org_claim_n: dict[str, int] = {}
    drug_count: dict[str, int] = {}
    doctor_drug: dict[str, dict[str, int]] = {}
    for c in claims:
        org = c.get("org_name", "?")
        org_paid[org] = org_paid.get(org, 0) + (c.get("insurance_paid_cny", 0) or 0)
        org_claim_n[org] = org_claim_n.get(org, 0) + 1
        drug = c.get("drug_name", "?")
        drug_count[drug] = drug_count.get(drug, 0) + 1
        doc = c.get("doctor_name", "?")
        doctor_drug.setdefault(doc, {})
        doctor_drug[doc][drug] = doctor_drug[doc].get(drug, 0) + 1

    lines = ["【监管数据】", f"结算记录总数：{len(claims)}"]

    # fund risk
    try:
        fund = assess_fund_risk(claims)
        lines.append(
            f"基金：额度¥{fund['fund_endowment_cny']:,.0f}，月均支出¥{fund['avg_monthly_spend_cny']:,.0f}，"
            f"可支付{fund['solvency_months']:.1f}月，环比{fund['mom_growth']:+.1%}，风险等级{fund['fund_level']}"
        )
    except Exception:
        pass

    # orgs
    lines.append("\n各机构医保支付（Top）：")
    for org, paid in sorted(org_paid.items(), key=lambda x: -x[1])[:8]:
        lines.append(f"  - {org}：{org_claim_n[org]}笔，医保支付¥{paid:,.0f}")

    # leads (use store if present, else recompute)
    leads = await store.list_leads(limit=5000)
    if not leads:
        try:
            leads = [l.model_dump() for l in mine_leads(claims)]
            leads += [l.model_dump() for l in detect_fraud(claims)]
        except Exception:
            leads = []
    if leads:
        lines.append(f"\n违规线索（共{len(leads)}条，Top 12）：")
        for l in sorted(leads, key=lambda x: -x.get("risk_score", 0))[:12]:
            lines.append(
                f"  - [{l.get('severity','?')}] {l.get('lead_type','?')} | "
                f"{l.get('org_name','?')} | {l.get('doctor_name','') or ''} | "
                f"{l.get('drug','') or ''} | 风险分{l.get('risk_score',0):.0f} | "
                f"{l.get('description','')[:50]}"
            )

    # org risk cards
    try:
        orgs = assess_org_risk(claims)
        red = [c for c in orgs["cards"] if c["level"] in ("red", "yellow")]
        if red:
            lines.append("\n红黄牌机构：")
            for c in red:
                lines.append(f"  - [{c['level']}] {c['org_name']}：综合分{c['risk_score']:.0f}，"
                             f"医保支付¥{c['insurance_paid_cny']:,.0f}")
    except Exception:
        pass

    # top doctors by drug volume (common question)
    lines.append("\n高频开药医生（Top 8）：")
    doc_total = {d: sum(drugs.values()) for d, drugs in doctor_drug.items()}
    for doc, n in sorted(doc_total.items(), key=lambda x: -x[1])[:8]:
        top_drug = max(doctor_drug[doc].items(), key=lambda kv: kv[1])
        lines.append(f"  - {doc}：共{n}笔，主开{top_drug[0]}({top_drug[1]}次)")

    return "\n".join(lines)


async def stream_copilot_answer(question: str) -> AsyncIterator[str]:
    """Stream the LLM answer token-by-token (SSE chunks)."""
    context = await build_data_context()
    prompt = f"{context}\n\n【用户问题】{question}"

    client = _get_client()
    logger.info(f"[copilot] question: {question[:60]}")
    try:
        async with client.messages.stream(
            model=settings.llm_model,
            max_tokens=1024,
            system=_SYSTEM,
            messages=[{"role": "user", "content": prompt}],
        ) as stream:
            async for text in stream.text_stream:
                yield text
    except Exception as e:
        logger.error(f"[copilot] stream failed: {e}")
        yield f"\n\n（助手暂时不可用：{e}）"


async def copilot_answer(question: str) -> str:
    """Non-streaming variant (collects full text). Used for tests/fallback."""
    chunks: list[str] = []
    async for t in stream_copilot_answer(question):
        chunks.append(t)
    return "".join(chunks)
