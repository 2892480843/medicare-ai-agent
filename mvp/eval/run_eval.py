"""Batch evaluation runner.

Usage:
    cd mvp
    # All 100 cases, mock KnowS (no live keys), serial:
    KNOWS_MODE=mock python -m eval.run_eval ../测试数据/黄金集_100张处方.csv

    # Limit to N cases, with concurrency=5:
    KNOWS_MODE=mock python -m eval.run_eval ../测试数据/黄金集_100张处方.csv --limit 20 --concurrency 5

Outputs:
    ./eval_report.md
    ./eval_raw.json
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from datetime import datetime
from pathlib import Path

# Allow `python -m eval.run_eval` from mvp/
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.logger import logger, setup_logging
from app.services.agent.orchestrator import AuditOrchestrator
from app.services.knows.factory import make_knows_client

from .load_cases import GoldenCase, load_golden
from .metrics import CaseResult, compute
from .report import save


async def _run_one(
    case: GoldenCase,
    orchestrator: AuditOrchestrator,
    sem: asyncio.Semaphore,
) -> CaseResult:
    async with sem:
        t0 = time.monotonic()
        try:
            report = await orchestrator.audit(case.prescription)
            duration_ms = (time.monotonic() - t0) * 1000
            return CaseResult(
                case_id=case.prescription.case_id,
                expected_outcome=case.expected_outcome,
                expected_type=case.expected_violation_type,
                predicted=report.violations,
                duration_ms=duration_ms,
            )
        except Exception as e:
            logger.error(f"[{case.prescription.case_id}] failed: {e}")
            return CaseResult(
                case_id=case.prescription.case_id,
                expected_outcome=case.expected_outcome,
                expected_type=case.expected_violation_type,
                duration_ms=(time.monotonic() - t0) * 1000,
                error=str(e),
            )


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("csv_path", help="path to 黄金集_100张处方.csv")
    parser.add_argument("--limit", type=int, default=0,
                        help="limit number of cases (0 = all)")
    parser.add_argument("--concurrency", type=int, default=4,
                        help="parallel audits (respect LLM rate limit)")
    parser.add_argument("--out-md", default="eval_report.md")
    parser.add_argument("--out-json", default="eval_raw.json")
    args = parser.parse_args()

    setup_logging()
    cases = load_golden(args.csv_path)
    if args.limit > 0:
        cases = cases[: args.limit]
    logger.info(f"loaded {len(cases)} golden cases")

    knows = make_knows_client()
    orchestrator = AuditOrchestrator(knows)
    sem = asyncio.Semaphore(args.concurrency)

    try:
        results = await asyncio.gather(*[
            _run_one(c, orchestrator, sem) for c in cases
        ])
    finally:
        await knows.aclose()

    m = compute(results)

    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    save(m, args.out_md, ts)
    Path(args.out_json).write_text(
        json.dumps(
            [
                {
                    "case_id": r.case_id,
                    "expected_outcome": r.expected_outcome,
                    "expected_type": r.expected_type,
                    "predicted": [v.model_dump(exclude={"evidences"}) for v in r.predicted],
                    "duration_ms": r.duration_ms,
                    "error": r.error,
                }
                for r in results
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    print("\n=========== 评测结果速览 ===========")
    print(f"用例总数: {m.total}  错误: {m.errors}")
    print(f"二元 召回 {m.binary_recall:.1%} | 精确 {m.binary_precision:.1%} | F1 {m.binary_f1:.1%}")
    print(f"类型召回: {m.type_recall:.1%}")
    print(f"P50 / P95 耗时: {m.p50_ms:.0f} / {m.p95_ms:.0f} ms")
    print(f"\n报告: {args.out_md}")
    print(f"原始: {args.out_json}")


if __name__ == "__main__":
    asyncio.run(main())
