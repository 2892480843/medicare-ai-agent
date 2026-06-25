"""End-to-end demo.

Usage:
    cd mvp && python -m examples.demo_audit

Requires .env configured with valid KNOWS_API_KEYS and LLM_API_KEY.
"""
import asyncio

from app.core.logger import logger, setup_logging
from app.services.agent.orchestrator import AuditOrchestrator
from app.services.knows.client import KnowsClient
from app.services.parser.prescription import parse_text

DEMO_TEXT = """
患者：王某某，女，68 岁
检验：肌酐 132 μmol/L，eGFR 42
诊断：J06.9 急性上呼吸道感染（病毒性）；E11.9 2 型糖尿病
处方：
  1) 阿奇霉素片 0.25g  每次 0.5g，每日 1 次，口服，7 天
  2) 二甲双胍片 0.5g  每次 1g，每日 3 次，口服，30 天
  3) 辛伐他汀 40mg 每晚 1 次 口服 30 天
     + 红霉素肠溶片 0.5g 每日 4 次 口服 5 天
"""


async def main():
    setup_logging()
    logger.info("=== 循证明鉴 Demo ===")

    knows = KnowsClient()
    try:
        rx = await parse_text(DEMO_TEXT, case_id="DEMO-001")
        logger.info(
            f"解析得到 {len(rx.medications)} 个药品，{len(rx.diagnosis)} 个诊断"
        )

        report = await AuditOrchestrator(knows).audit(rx)

        print("\n===== 稽核报告 =====")
        print(f"病例: {report.case_id}")
        print(f"违规数: {len(report.violations)}")
        print(f"估算金额: ¥{report.total_estimated_amount_cny:.2f}")
        print(f"耗时: {report.audit_duration_ms} ms")
        for i, v in enumerate(report.violations, 1):
            print(f"\n[{i}] {v.type} | {v.severity} | {v.drug}")
            print(f"    判定: {v.verdict}")
            print(f"    {v.description}")
            print(f"    建议: {v.suggested_action}")
            for e in v.evidences[:2]:
                print(f"    证据[{e.source}] {e.title}")
    finally:
        await knows.aclose()


if __name__ == "__main__":
    asyncio.run(main())
