"""A/B noise-band driver for the RCT/clinical-trial evidence ablation.

Runs the 100-case golden eval N times per arm (RCT off / on), flipping
`settings.enable_trial_evidence` IN-PROCESS so the KnowS cache stays warm and
the LLM is the only varying factor between arms. Arms are interleaved each round
to control for live-API drift over the ~30 min window.

Goal: upgrade the n=1 finding ("RCT lifts type accuracy, precision-neutral")
to a noise band so we can tell signal from DeepSeek run-to-run variance.

Usage (from mvp/):
    .venv/bin/python -m eval.ab_repeat              # 3 runs/arm (default)
    REPEATS=4 CONC=4 .venv/bin/python -m eval.ab_repeat
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import settings
from app.core.logger import logger, setup_logging
from app.services.agent.orchestrator import AuditOrchestrator
from app.services.knows.factory import make_knows_client

from .load_cases import load_golden
from .metrics import compute
from .run_eval import _run_one

CSV = "../测试数据/黄金集_100张处方.csv"
REPEATS = int(os.getenv("REPEATS", "3"))
CONC = int(os.getenv("CONC", "4"))


async def run_once(cases, knows) -> dict:
    orch = AuditOrchestrator(knows)
    sem = asyncio.Semaphore(CONC)
    results = await asyncio.gather(*[_run_one(c, orch, sem) for c in cases])
    m = compute(results)
    return {
        "recall": m.binary_recall,
        "precision": m.binary_precision,
        "type_recall": m.type_recall,
        "fp": m.binary_fp,
        "fp_ids": sorted(r.case_id for r in m.false_positives),
        "p95_ms": m.p95_ms,
        "errors": m.errors,
    }


def band(vals: list[float]) -> tuple[float, float, float]:
    return min(vals), sum(vals) / len(vals), max(vals)


async def main():
    setup_logging()
    logger.info(f"A/B repeat: {REPEATS} runs/arm, conc={CONC} (interleaved)")
    cases = load_golden(CSV)
    knows = make_knows_client()
    arms: dict[str, list[dict]] = {"OFF": [], "ON": []}
    try:
        for i in range(REPEATS):
            for arm, flag in (("OFF", False), ("ON", True)):
                settings.enable_trial_evidence = flag
                r = await run_once(cases, knows)
                arms[arm].append(r)
                print(
                    f"[RCT-{arm} #{i + 1}] recall={r['recall']:.1%} "
                    f"prec={r['precision']:.1%} type={r['type_recall']:.1%} "
                    f"FP={r['fp']}{r['fp_ids']} P95={r['p95_ms']:.0f}ms "
                    f"err={r['errors']}",
                    flush=True,
                )
    finally:
        await knows.aclose()

    print("\n=========== A/B 噪声带汇总 ===========")
    print(f"(每臂 n={REPEATS}，KnowS 缓存恒定，仅 LLM 变动)\n")
    for arm in ("OFF", "ON"):
        runs = arms[arm]
        pr = band([r["precision"] for r in runs])
        ty = band([r["type_recall"] for r in runs])
        rc = band([r["recall"] for r in runs])
        print(f"RCT-{arm}:")
        print(f"  精确率   均 {pr[1]:.1%}  带 [{pr[0]:.1%} – {pr[2]:.1%}]")
        print(f"  类型召回 均 {ty[1]:.1%}  带 [{ty[0]:.1%} – {ty[2]:.1%}]")
        print(f"  召回     均 {rc[1]:.1%}  带 [{rc[0]:.1%} – {rc[2]:.1%}]")

    on_ty = band([r["type_recall"] for r in arms["ON"]])
    off_ty = band([r["type_recall"] for r in arms["OFF"]])
    on_pr = band([r["precision"] for r in arms["ON"]])
    off_pr = band([r["precision"] for r in arms["OFF"]])
    print("\n--- 判读（带不重叠才算超出噪声） ---")
    print(
        f"类型召回: ON[{on_ty[0]:.1%},{on_ty[2]:.1%}] vs OFF[{off_ty[0]:.1%},{off_ty[2]:.1%}]"
        f"  → {'不重叠 ✅ RCT 提升确认' if on_ty[0] > off_ty[2] else '重叠 ⚠ 提升在噪声内'}"
    )
    print(
        f"精确率:   ON[{on_pr[0]:.1%},{on_pr[2]:.1%}] vs OFF[{off_pr[0]:.1%},{off_pr[2]:.1%}]"
        f"  → {'OFF 整体更高 ⚠ RCT 有嫌疑' if off_pr[0] > on_pr[2] else '重叠 ✅ RCT 未拖精确率'}"
    )

    Path("eval_ab_repeat.json").write_text(
        json.dumps(arms, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("\n原始: eval_ab_repeat.json")


if __name__ == "__main__":
    asyncio.run(main())
