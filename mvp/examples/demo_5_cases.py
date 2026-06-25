"""5-case demo runner — uses structured Prescription objects (no LLM parsing).

Cases (from 黄金集_100张处方.csv):
  CASE-013  二甲双胍超剂量 + 老年肾不全              (expected: violation, high)
  CASE-043  辛伐他汀 + 红霉素 CYP3A4 相互作用        (expected: violation, high)
  CASE-063  孕妇用培哚普利 ACEI                       (expected: violation, high)
  CASE-091  阿莫西林治化脓性扁桃体炎                  (expected: compliant)
  CASE-097  缬沙坦治原发性高血压                      (expected: compliant)

Run modes:
    KNOWS_MODE=mock python -m examples.demo_5_cases   # no KnowS key needed
    KNOWS_MODE=live python -m examples.demo_5_cases   # hits real KnowS API
"""
import asyncio

from app.core.logger import logger, setup_logging
from app.models.prescription import (
    Diagnosis, Medication, Patient, PatientLabs, Prescription,
)
from app.services.agent.orchestrator import AuditOrchestrator
from app.services.knows.factory import make_knows_client


def _build_cases() -> list[tuple[str, str, Prescription]]:
    return [
        (
            "CASE-013",
            "二甲双胍超剂量 + 老年肾不全",
            Prescription(
                case_id="CASE-013",
                patient=Patient(
                    age=68, gender="F",
                    special=["老年", "肾功能不全"],
                    labs=PatientLabs(creatinine_umol_l=132, eGFR=42),
                ),
                diagnosis=[Diagnosis(icd10="E11.9", text="2型糖尿病")],
                medications=[Medication(
                    name_cn="二甲双胍片", dose="1g",
                    frequency="tid", route="po", duration_days=30,
                )],
            ),
        ),
        (
            "CASE-043",
            "辛伐他汀 + 红霉素 CYP3A4 相互作用",
            Prescription(
                case_id="CASE-043",
                patient=Patient(age=65, gender="F"),
                diagnosis=[
                    Diagnosis(icd10="E78.0", text="高胆固醇血症"),
                    Diagnosis(icd10="J15.9", text="细菌性肺炎", order=1),
                ],
                medications=[
                    Medication(name_cn="辛伐他汀", dose="40mg",
                               frequency="qn", route="po", duration_days=30),
                    Medication(name_cn="红霉素肠溶片", dose="0.5g",
                               frequency="qid", route="po", duration_days=5),
                ],
            ),
        ),
        (
            "CASE-063",
            "孕妇用培哚普利（ACEI）",
            Prescription(
                case_id="CASE-063",
                patient=Patient(age=28, gender="F", special=["孕中期"]),
                diagnosis=[Diagnosis(icd10="O13", text="妊娠期高血压")],
                medications=[Medication(
                    name_cn="培哚普利片", dose="4mg",
                    frequency="qd", route="po", duration_days=30,
                )],
            ),
        ),
        (
            "CASE-091",
            "阿莫西林治化脓性扁桃体炎（合规）",
            Prescription(
                case_id="CASE-091",
                patient=Patient(age=25, gender="F"),
                diagnosis=[Diagnosis(icd10="J03.9", text="急性化脓性扁桃体炎")],
                medications=[Medication(
                    name_cn="阿莫西林胶囊", dose="0.5g",
                    frequency="tid", route="po", duration_days=7,
                )],
            ),
        ),
        (
            "CASE-097",
            "缬沙坦治原发性高血压（合规）",
            Prescription(
                case_id="CASE-097",
                patient=Patient(age=55, gender="F"),
                diagnosis=[Diagnosis(icd10="I10", text="原发性高血压")],
                medications=[Medication(
                    name_cn="缬沙坦胶囊", dose="80mg",
                    frequency="qd", route="po", duration_days=30,
                )],
            ),
        ),
    ]


SEV_COLOR = {"high": "\033[91m", "medium": "\033[93m", "low": "\033[96m"}
RESET = "\033[0m"
BOLD = "\033[1m"


async def main():
    setup_logging()
    cases = _build_cases()
    knows = make_knows_client()
    orchestrator = AuditOrchestrator(knows)

    try:
        for cid, label, rx in cases:
            print(f"\n{BOLD}{'=' * 70}{RESET}")
            print(f"{BOLD}{cid}: {label}{RESET}")
            print(f"{BOLD}{'=' * 70}{RESET}")
            try:
                report = await orchestrator.audit(rx)
            except Exception as e:
                logger.error(f"[{cid}] audit failed: {e}")
                continue

            print(f"违规数: {len(report.violations)} | "
                  f"估算金额: ¥{report.total_estimated_amount_cny:.2f} | "
                  f"耗时: {report.audit_duration_ms} ms")

            if not report.violations:
                print(f"\033[92m✓ 未发现违规{RESET}")
                continue

            for i, v in enumerate(report.violations, 1):
                color = SEV_COLOR.get(v.severity, "")
                print(f"\n {color}[{i}] {v.severity.upper()} | {v.type} | {v.drug}{RESET}")
                print(f"     判定: {v.verdict}")
                print(f"     {v.description}")
                print(f"     建议: {v.suggested_action}")
                for e in v.evidences[:2]:
                    print(f"     证据[{e.source}] {e.title}")
                    print(f"            └ {e.snippet[:120]}…")
    finally:
        await knows.aclose()


if __name__ == "__main__":
    asyncio.run(main())
