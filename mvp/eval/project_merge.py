"""Offline projection: what would the eval score if the orchestrator MERGED
rule-engine findings into the (already-captured) LLM predictions?

This reuses the real LLM outputs recorded in eval_raw.json (no new API spend)
and unions them with a fresh, deterministic run of RuleBasedAuditor over the
same golden prescriptions. Because the merge only ADDS findings, it gives an
honest lower bound on the recall lift a hybrid orchestrator would deliver, and
it surfaces any precision risk (rule engine firing on compliant cases).

Usage:
    cd mvp
    .venv/bin/python -m eval.project_merge \
        ../测试数据/黄金集_100张处方.csv eval_raw.json
"""
from __future__ import annotations

import asyncio
import json
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.services.agent.rule_engine import RuleBasedAuditor

from .load_cases import load_golden
from .metrics import CaseResult, compute


@dataclass
class _V:
    """Minimal stand-in for a Violation — metrics only read .type."""
    type: str
    drug: str = ""


def _fmt(name: str, m) -> str:
    return (
        f"{name:<22} 召回 {m.binary_recall:5.1%} | 精确 {m.binary_precision:5.1%} | "
        f"F1 {m.binary_f1:5.1%} | 类型召回 {m.type_recall:5.1%} | "
        f"TP={m.binary_tp} FP={m.binary_fp} FN={m.binary_fn} TN={m.binary_tn}"
    )


async def main():
    csv_path, raw_path = sys.argv[1], sys.argv[2]
    cases = {c.prescription.case_id: c for c in load_golden(csv_path)}
    raw = {r["case_id"]: r for r in json.loads(Path(raw_path).read_text("utf-8"))}

    auditor = RuleBasedAuditor()

    llm_results, rule_results, merge_results = [], [], []
    rule_fp_on_compliant: list[tuple[str, list[str]]] = []

    for cid, case in cases.items():
        r = raw.get(cid, {})
        expected_outcome = case.expected_outcome
        expected_type = case.expected_violation_type

        llm_v = [_V(v["type"], v.get("drug", "")) for v in (r.get("predicted") or [])]
        rule_report = await auditor.audit(case.prescription)
        rule_v = [_V(v.type, v.drug) for v in rule_report.violations]

        # union, dedup on (type, drug)
        seen, merged = set(), []
        for v in llm_v + rule_v:
            k = (v.type, v.drug)
            if k not in seen:
                seen.add(k)
                merged.append(v)

        def mk(pred):
            return CaseResult(cid, expected_outcome, expected_type, predicted=pred)

        llm_results.append(mk(llm_v))
        rule_results.append(mk(rule_v))
        merge_results.append(mk(merged))

        if expected_outcome == "compliant" and rule_v:
            rule_fp_on_compliant.append((cid, [v.type for v in rule_v]))

    print("=" * 100)
    print(_fmt("① LLM-only (基线)", compute(llm_results)))
    print(_fmt("② Rule-only", compute(rule_results)))
    print(_fmt("③ LLM ∪ Rule (合并)", compute(merge_results)))
    print("=" * 100)

    if rule_fp_on_compliant:
        print(f"\n⚠ 规则引擎在合规用例上误报 {len(rule_fp_on_compliant)} 例（合并会引入新 FP）：")
        for cid, types in rule_fp_on_compliant:
            print(f"   {cid}: {types}")
    else:
        print("\n✓ 规则引擎在所有合规用例上保持沉默（合并不会引入新 FP）")

    # which expected-violation cases does the merge newly recover vs LLM-only?
    m_llm = compute(llm_results)
    recovered_fn = {r.case_id for r in m_llm.false_negatives} - {
        r.case_id for r in compute(merge_results).false_negatives
    }
    if recovered_fn:
        print(f"\n✓ 合并新挽回的漏检 (FN→TP): {sorted(recovered_fn)}")


if __name__ == "__main__":
    asyncio.run(main())
