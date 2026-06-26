"""Render Metrics into a Markdown report."""
from __future__ import annotations

from pathlib import Path

from .metrics import Metrics

TYPE_LABEL_CN = {
    "off_label_use": "超适应症",
    "overdose": "超剂量",
    "wrong_route": "途径错误",
    "wrong_frequency": "频次错误",
    "duration_too_long": "疗程过长",
    "duration_too_short": "疗程过短",
    "interaction": "联合用药禁忌",
    "duplicate": "重复用药",
    "contraindicated_population": "人群禁忌",
    "not_first_line": "非一线方案",
    "lack_of_evidence": "缺循证支持",
}


def render(m: Metrics, ts: str) -> str:
    lines: list[str] = []
    lines.append(f"# 医审星云 黄金集评测报告\n\n")
    lines.append(f"运行时间: {ts}\n\n")

    lines.append("## 〇、口径说明\n\n")
    lines.append("- **二元召回率** = 检出 ≥1 条违规的真违规用例占比（不论类型是否命中）；**按类型召回率** = 连违规类型也判对的占比，是更严口径，应优先引用后者。\n")
    lines.append("- **特异度 / 误报率** 在合规（阴性）用例上计算；**精确率** 需正负混合用例才有统计意义。\n")
    lines.append("- 本报告为 **orchestrator 实跑**结果；`eval.project_merge` 的「LLM∪规则」是**离线投影（非实跑）**，二者请勿混引。\n\n")

    lines.append("## 一、整体指标\n\n")
    lines.append("| 指标 | 值 |\n|---|---|\n")
    lines.append(f"| 总用例数 | {m.total}（违规/可疑 {m.positives_total} · 合规 {m.negatives_total}） |\n")
    lines.append(f"| 评测错误 | {m.errors} |\n")
    lines.append(f"| TP（真违规 & 检出） | {m.binary_tp} |\n")
    lines.append(f"| FP（合规 & 误判违规） | {m.binary_fp} |\n")
    lines.append(f"| FN（真违规 & 漏判） | {m.binary_fn} |\n")
    lines.append(f"| TN（合规 & 正确放行） | {m.binary_tn} |\n")
    if m.positives_total:
        lines.append(f"| **二元召回率** | **{m.binary_recall:.1%}** |\n")
        lines.append(f"| **按类型召回率**（严口径） | **{m.type_recall:.1%}** |\n")
        lines.append(f"| 二元精确率 | {m.binary_precision:.1%} |\n")
        lines.append(f"| 二元 F1 | {m.binary_f1:.1%} |\n")
    else:
        lines.append("| 二元召回率 / 精确率 | N/A（纯阴性集，无正例） |\n")
    if m.negatives_total:
        lines.append(f"| **特异度（合规放行率）** | **{m.specificity:.1%}** |\n")
        lines.append(f"| **误报率（FP rate）** | **{m.fp_rate:.1%}** |\n")
    lines.append(f"| P50 耗时 | {m.p50_ms:.0f} ms |\n")
    lines.append(f"| P95 耗时 | {m.p95_ms:.0f} ms |\n\n")

    lines.append("## 二、按违规类型分项\n\n")
    lines.append("| 类型 | 用例 | 任意检出 | 类型命中 | 类型召回 |\n")
    lines.append("|---|---|---|---|---|\n")
    for tname, s in sorted(m.by_type.items(), key=lambda kv: -kv[1].total):
        label = TYPE_LABEL_CN.get(tname, tname)
        lines.append(
            f"| {label}（{tname}） | {s.total} | {s.any_hit} | {s.type_hit} | {s.type_recall:.1%} |\n"
        )
    lines.append("\n")

    if m.false_positives:
        lines.append("## 三、误判清单（FP）\n\n")
        lines.append("| case_id | 期望 | 预测类型 |\n|---|---|---|\n")
        for r in m.false_positives:
            types = "; ".join(v.type for v in r.predicted) or "—"
            lines.append(f"| {r.case_id} | compliant | {types} |\n")
        lines.append("\n")

    if m.false_negatives:
        lines.append("## 四、漏检清单（FN）\n\n")
        lines.append("| case_id | 期望类型 |\n|---|---|\n")
        for r in m.false_negatives:
            lines.append(f"| {r.case_id} | {r.expected_type} |\n")
        lines.append("\n")

    if m.type_misses:
        lines.append("## 五、类型偏移清单（检出但类型不符）\n\n")
        lines.append("| case_id | 期望类型 | 预测类型 |\n|---|---|---|\n")
        for r in m.type_misses:
            types = "; ".join(v.type for v in r.predicted) or "—"
            lines.append(f"| {r.case_id} | {r.expected_type} | {types} |\n")
        lines.append("\n")

    return "".join(lines)


def save(m: Metrics, path: str | Path, ts: str):
    Path(path).write_text(render(m, ts), encoding="utf-8")
