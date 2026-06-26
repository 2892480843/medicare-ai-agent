"""Self-contained HTML report renderer (PRD F5).

Input is an audit record that may come from:
  - a live AuditReport pydantic model (single-audit path)
  - a stored dict from AuditStore (the /reports/audit/{case_id} path)

Both shapes are normalized by `_as_dict`. The output is a single HTML string
with inline CSS so it renders identically anywhere and prints cleanly to PDF
via the browser.
"""
from __future__ import annotations

import html
from datetime import datetime
from typing import Any

from app.models.audit import AuditReport

TYPE_LABEL = {
    "off_label_use": "超适应症用药",
    "overdose": "超剂量用药",
    "wrong_route": "给药途径错误",
    "wrong_frequency": "给药频次错误",
    "duration_too_long": "疗程过长",
    "duration_too_short": "疗程过短",
    "interaction": "联合用药禁忌",
    "duplicate": "重复用药",
    "contraindicated_population": "特殊人群禁忌",
    "not_first_line": "未遵循一线治疗",
    "lack_of_evidence": "缺乏循证依据",
}
SEV_LABEL = {"high": "高危", "medium": "中危", "low": "低危"}
SEV_COLOR = {"high": "#dc2626", "medium": "#d97706", "low": "#ca8a04"}
VERDICT_LABEL = {
    "violation": "违规",
    "suspicious": "可疑",
    "needs_review": "待人工复核",
    "compliant": "合规",
}
SOURCE_LABEL = {
    "drug_label": "药品说明书",
    "guide": "临床指南",
    "paper_en": "英文论文",
    "paper_cn": "中文论文",
    "trial": "临床试验",
    "fallback_nmpa": "NMPA 兜底",
    "cache": "本地缓存",
}
ROUTE_LABEL = {
    "po": "口服", "iv": "静脉", "im": "肌注", "sc": "皮下",
    "topical": "外用", "inhale": "吸入", "sublingual": "舌下", "other": "其他",
}


def _as_dict(audit: Any) -> dict:
    if isinstance(audit, dict):
        return audit
    if isinstance(audit, AuditReport):
        return audit.model_dump()
    raise TypeError(f"unsupported audit type: {type(audit)}")


def _esc(s: Any) -> str:
    return html.escape("" if s is None else str(s))


def _med_line(m: dict) -> str:
    route = ROUTE_LABEL.get(m.get("route"), m.get("route", ""))
    return (
        f"{_esc(m.get('name_cn'))} {_esc(m.get('dose'))} · "
        f"{_esc(m.get('frequency'))} · {route} · {_esc(m.get('duration_days'))}天"
    )


def render_html(audit: Any, *, auditor_name: str = "", autoprint: bool = False) -> str:
    a = _as_dict(audit)
    rx = a.get("prescription") or {}
    patient = rx.get("patient") or {}
    labs = patient.get("labs") or {}
    violations = a.get("violations") or []
    now = datetime.now().strftime("%Y-%m-%d %H:%M")

    dx_html = "".join(
        f"<li><span class='tag tag-cyan'>{_esc(d.get('icd10'))}</span> {_esc(d.get('text'))}</li>"
        for d in rx.get("diagnosis", [])
    ) or "<li class='muted'>—</li>"
    med_html = "".join(f"<li>{_med_line(m)}</li>" for m in rx.get("medications", [])) or "<li class='muted'>—</li>"
    special = patient.get("special") or []
    special_html = "".join(f"<span class='tag tag-orange'>{_esc(s)}</span>" for s in special)
    labs_parts = []
    for k, lbl in (("creatinine_umol_l", "Cr"), ("eGFR", "eGFR"), ("alt", "ALT"), ("ast", "AST")):
        if labs.get(k) is not None:
            labs_parts.append(f"{lbl} {_esc(labs.get(k))}")
    labs_html = " · ".join(labs_parts) or "—"

    total = a.get("total_estimated_amount_cny") or a.get("total_amount_cny") or 0.0
    dur = a.get("audit_duration_ms") or a.get("duration_ms") or 0
    audited_at = (a.get("audited_at") or now)[:19].replace("T", " ")

    # Violations summary table
    if violations:
        rows_html = "".join(
            f"""
        <tr>
          <td><span class='sev sev-{v.get('severity','low')}'>{SEV_LABEL.get(v.get('severity'),'')}</span></td>
          <td>{_esc(TYPE_LABEL.get(v.get('type'), v.get('type')))}</td>
          <td class='drug'>{_esc(v.get('drug'))}</td>
          <td>{_esc(VERDICT_LABEL.get(v.get('verdict'), v.get('verdict')))}</td>
          <td class='amt'>¥{_esc(f"{(v.get('estimated_amount_cny') or 0):.2f}")}</td>
          <td>{_esc(v.get('suggested_action'))}</td>
        </tr>"""
            for v in violations
        )
        summary = f"""
      <table class='grid'>
        <thead><tr><th>严重度</th><th>违规类型</th><th>涉及药品</th><th>判定</th><th>估算金额</th><th>处置建议</th></tr></thead>
        <tbody>{rows_html}</tbody>
      </table>"""
    else:
        summary = "<div class='compliant-banner'>✅ 本次稽核未发现违规项</div>"

    # Per-violation evidence chain
    detail_blocks = []
    for i, v in enumerate(violations, 1):
        chain = "".join(f"<li>{_esc(step)}</li>" for step in v.get("reasoning_chain") or [])
        ev_items = []
        for e in v.get("evidences") or []:
            src = SOURCE_LABEL.get(e.get("source"), e.get("source"))
            title = _esc(e.get("title"))
            link = e.get("url")
            head = (
                f"<a href='{_esc(link)}' target='_blank'>{title} 🔗</a>"
                if link else f"<span>{title}</span>"
            )
            rel = e.get("relevance") or 0
            ev_items.append(
                f"<div class='ev'><span class='tag tag-blue'>{_esc(src)}</span> {head}"
                f"{f' <span class=rel>相关 {rel*100:.0f}%</span>' if rel else ''}"
                f"<div class='snippet'>{_esc(e.get('snippet'))}</div></div>"
            )
        ev_html = "".join(ev_items) or "<div class='muted'>（无引用证据）</div>"
        detail_blocks.append(f"""
    <section class='violation'>
      <h3><span class='sev sev-{v.get('severity','low')}'>#{i} {SEV_LABEL.get(v.get('severity'),'')}</span>
          {_esc(TYPE_LABEL.get(v.get('type'), v.get('type')))} — {_esc(v.get('drug'))}</h3>
      <p class='desc'>{_esc(v.get('description'))}</p>
      {f"<ol class='chain'>{chain}</ol>" if chain else ""}
      <div class='ev-title'>循证依据（{len(v.get('evidences') or [])}）</div>
      {ev_html}
    </section>""")
    detail_html = "".join(detail_blocks)

    # autoprint：报告加载后自动弹出打印对话框（前端「打印为PDF」走这条；普通查看不带）
    print_script = (
        "<script>window.addEventListener('load',function(){"
        "setTimeout(function(){window.print();},350);});</script>"
        if autoprint else ""
    )

    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>稽核报告 · {_esc(a.get('case_id'))}</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{ font-family: -apple-system, 'PingFang SC', 'Microsoft YaHei', sans-serif;
         color: #0f172a; margin: 0; padding: 40px; background: #fff; font-size: 13px; line-height: 1.6; }}
  .cover {{ text-align: center; padding: 28px 0 20px; border-bottom: 3px solid #2563eb; margin-bottom: 24px; }}
  .cover h1 {{ margin: 0 0 6px; font-size: 24px; color: #1e3a8a; }}
  .cover .sub {{ color: #475569; font-size: 13px; }}
  .meta {{ display: flex; gap: 32px; justify-content: center; margin-top: 14px; flex-wrap: wrap; }}
  .meta div {{ font-size: 12px; color: #475569; }}
  .meta b {{ color: #0f172a; }}
  h2 {{ font-size: 15px; color: #1e40af; border-left: 4px solid #2563eb; padding-left: 10px; margin: 26px 0 12px; }}
  .info-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 8px 24px; }}
  .info-grid div {{ padding: 6px 0; border-bottom: 1px dashed #e2e8f0; }}
  .info-grid b {{ color: #64748b; font-weight: 500; margin-right: 8px; }}
  ul.clean {{ list-style: none; padding: 0; margin: 4px 0; }}
  ul.clean li {{ padding: 3px 0; }}
  .tag {{ display: inline-block; padding: 1px 8px; border-radius: 4px; font-size: 11px; margin-right: 4px; }}
  .tag-cyan {{ background: #cffafe; color: #0e7490; }} .tag-blue {{ background: #dbeafe; color: #1e40af; }}
  .tag-orange {{ background: #fed7aa; color: #9a3412; }}
  table.grid {{ width: 100%; border-collapse: collapse; margin-top: 8px; font-size: 12px; }}
  table.grid th {{ background: #f1f5f9; padding: 8px; text-align: left; border: 1px solid #e2e8f0; }}
  table.grid td {{ padding: 8px; border: 1px solid #e2e8f0; vertical-align: top; }}
  .drug {{ font-weight: 600; }} .amt {{ color: #dc2626; font-weight: 600; white-space: nowrap; }}
  .sev {{ display: inline-block; padding: 2px 8px; border-radius: 4px; font-size: 11px; font-weight: 600; color: #fff; }}
  .sev-high {{ background: #dc2626; }} .sev-medium {{ background: #d97706; }} .sev-low {{ background: #ca8a04; }}
  .compliant-banner {{ background: #ecfdf5; color: #065f46; padding: 18px; text-align: center; border-radius: 8px; font-size: 16px; }}
  .violation {{ border: 1px solid #e2e8f0; border-radius: 8px; padding: 14px 16px; margin: 12px 0; }}
  .violation h3 {{ margin: 0 0 6px; font-size: 13px; }}
  .desc {{ color: #334155; margin: 4px 0 8px; }}
  ol.chain {{ margin: 6px 0; padding-left: 20px; }} ol.chain li {{ padding: 2px 0; color: #475569; }}
  .ev-title {{ font-weight: 600; color: #059669; margin: 10px 0 6px; }}
  .ev {{ background: #f8fafc; border-radius: 6px; padding: 8px 10px; margin: 6px 0; }}
  .ev a {{ color: #1e40af; text-decoration: none; font-weight: 600; }}
  .snippet {{ color: #475569; margin-top: 4px; font-size: 12px; white-space: pre-wrap; }}
  .rel {{ color: #64748b; font-size: 11px; }}
  .totals {{ display: flex; gap: 20px; margin: 14px 0; }}
  .totals .card {{ flex: 1; background: #f8fafc; border-radius: 8px; padding: 12px; text-align: center; }}
  .totals .card .num {{ font-size: 22px; font-weight: 700; }} .totals .card .lbl {{ color: #64748b; font-size: 12px; }}
  .muted {{ color: #94a3b8; }}
  .sign {{ margin-top: 36px; display: flex; gap: 60px; }}
  .sign div {{ border-top: 1px solid #475569; padding-top: 4px; width: 200px; font-size: 12px; color: #475569; }}
  .footer {{ margin-top: 28px; padding-top: 12px; border-top: 1px solid #e2e8f0; font-size: 11px; color: #94a3b8; text-align: center; }}
  @media print {{ body {{ padding: 16px; }} .violation, table.grid {{ break-inside: avoid; }} }}
</style></head>
<body>
  <div class='cover'>
    <h1>医审星云 · 医保用药合规稽核报告</h1>
    <div class='sub'>EvidenceLens — 处方循证合规稽核与证据链举证</div>
    <div class='meta'>
      <div>病例编号 <b>{_esc(a.get('case_id'))}</b></div>
      <div>稽核时间 <b>{_esc(audited_at)}</b></div>
      <div>稽核耗时 <b>{_esc(dur)} ms</b></div>
      <div>报告生成 <b>{now}</b></div>
    </div>
  </div>

  <div class='totals'>
    <div class='card'><div class='num' style='color:#dc2626'>{len(violations)}</div><div class='lbl'>违规项数</div></div>
    <div class='card'><div class='num' style='color:#d97706'>¥{total:.2f}</div><div class='lbl'>估算违规金额（CNY）</div></div>
    <div class='card'><div class='num' style='color:#2563eb'>{sum(len(v.get('evidences') or []) for v in violations)}</div><div class='lbl'>引用证据条数</div></div>
  </div>

  <h2>一、处方明细</h2>
  <div class='info-grid'>
    <div><b>患者：</b>{_esc(patient.get('age'))} 岁 / {_esc('男' if patient.get('gender')=='M' else '女')} {special_html}</div>
    <div><b>关键检验：</b>{labs_html}</div>
  </div>
  <p style='margin:10px 0 4px'><b>诊断</b></p>
  <ul class='clean'>{dx_html}</ul>
  <p style='margin:10px 0 4px'><b>用药明细</b></p>
  <ul class='clean'>{med_html}</ul>

  <h2>二、违规判定汇总</h2>
  {summary}

  <h2>三、逐条违规 · 循证证据链</h2>
  {detail_html if detail_html else "<div class='muted'>无违规项。</div>"}

  <div class='sign'>
    <div>稽核员签字：{_esc(auditor_name) or '&nbsp;'}</div>
    <div>日期：{datetime.now().strftime('%Y-%m-%d')}</div>
  </div>

  <div class='footer'>
    本报告由「医审星云」智能稽核 Agent 自动生成，所有违规判定均附循证证据出处，仅作辅助参考，
    最终扣款判定须由医保稽核员复核签字。· EvidenceLens v1.0
  </div>
  {print_script}
</body></html>"""
