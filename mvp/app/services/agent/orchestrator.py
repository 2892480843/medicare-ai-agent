import asyncio
import time

from app.config import settings
from app.core.exceptions import LLMError
from app.core.logger import logger
from app.models.audit import AuditReport, Hypothesis, Violation
from app.models.evidence import Evidence
from app.models.prescription import Prescription
from app.services.knows.client import KnowsClient

from .critique import self_critique
from .hypothesis import generate_hypotheses
from .judge import judge_hypothesis


class AuditOrchestrator:
    """End-to-end audit pipeline.

    Step 1 — Hypothesis generation (LLM)
    Step 2 — Parallel evidence retrieval (KnowS API)
    Step 3 — Per-hypothesis judging (LLM, grounded in evidence)
    Step 4 — Self-critique / LLM-as-Judge (LLM)

    On any LLMError and settings.llm_fallback_to_rules=True, the whole audit
    transparently degrades to the rule engine so callers (API, batch) never see
    a 500 from a missing/invalid key — see audit_with_fallback().
    """

    def __init__(self, knows: KnowsClient):
        self.knows = knows

    async def audit(self, rx: Prescription) -> AuditReport:
        return await self.audit_with_fallback(rx)

    async def audit_with_fallback(self, rx: Prescription) -> AuditReport:
        try:
            return await self._audit_llm(rx)
        except LLMError as e:
            if settings.llm_fallback_to_rules:
                logger.warning(
                    f"[{rx.case_id}] LLM unavailable ({e}); "
                    "falling back to rule engine"
                )
                from .rule_engine import RuleBasedAuditor
                report = await RuleBasedAuditor().audit(rx)
                report.metadata = {
                    **report.metadata,
                    "engine": "rule_fallback",
                    "llm_error": str(e)[:200],
                }
                return report
            raise

    async def _audit_llm(self, rx: Prescription) -> AuditReport:
        t0 = time.monotonic()

        logger.info(f"[{rx.case_id}] step 1: hypothesis generation")
        hypotheses = await generate_hypotheses(rx)
        logger.info(f"[{rx.case_id}] {len(hypotheses)} hypotheses")

        logger.info(f"[{rx.case_id}] step 2-3: evidence + judging (parallel)")
        verdicts = await asyncio.gather(
            *[self._verify(rx, h) for h in hypotheses],
            return_exceptions=True,
        )

        violations: list[Violation] = []
        for v in verdicts:
            if isinstance(v, Exception):
                # Surface non-LLM errors; LLMError will be caught by the
                # fallback wrapper above to trigger rule-engine degradation.
                if isinstance(v, LLMError):
                    raise v
                logger.error(f"[{rx.case_id}] verify failed: {v}")
            elif v is not None:
                violations.append(v)

        logger.info(
            f"[{rx.case_id}] step 4: self-critique on {len(violations)} candidates"
        )
        violations = await self_critique(rx, violations)

        # Step 5 — ensemble: union deterministic rule-engine findings. The rule
        # engine catches well-defined patterns the LLM misses (specific drug
        # interactions, dose ceilings, contraindications) and is silent on
        # compliant prescriptions (verified zero-FP on the 100-case golden set),
        # so the merge lifts recall without a precision cost. LLM findings win
        # on overlap because they carry retrieved KnowS evidence.
        engine = "llm"
        if settings.merge_rule_engine:
            from .rule_engine import RuleBasedAuditor
            try:
                rule_report = await RuleBasedAuditor().audit(rx)
                before = len(violations)
                violations = self._merge(violations, rule_report.violations)
                added = len(violations) - before
                if added:
                    logger.info(f"[{rx.case_id}] rule-engine merged +{added}")
                    engine = "llm+rule"
            except Exception as e:  # never let the ensemble break the audit
                logger.warning(f"[{rx.case_id}] rule-engine merge skipped: {e}")

        elapsed_ms = int((time.monotonic() - t0) * 1000)
        return AuditReport(
            case_id=rx.case_id,
            prescription=rx,
            violations=violations,
            total_estimated_amount_cny=sum(
                v.estimated_amount_cny or 0.0 for v in violations
            ),
            audit_duration_ms=elapsed_ms,
            metadata={"hypotheses_count": len(hypotheses), "engine": engine},
        )

    @staticmethod
    def _merge(
        llm_v: list[Violation], rule_v: list[Violation]
    ) -> list[Violation]:
        """Union LLM and rule-engine violations, deduped on (type, head-drug).

        Head-drug is the part before '+' so an interaction "阿托伐他汀+氟康唑"
        from the rule engine collapses onto an LLM "阿托伐他汀" of the same type
        (LLM version kept — it carries KnowS evidence). Rule findings the LLM
        missed are appended.
        """
        def key(v: Violation) -> tuple[str, str]:
            return (v.type, (v.drug or "").split("+")[0].strip())

        seen = {key(v) for v in llm_v}
        merged = list(llm_v)
        for v in rule_v:
            if key(v) not in seen:
                seen.add(key(v))
                merged.append(v)
        return merged

    async def _verify(
        self, rx: Prescription, h: Hypothesis
    ) -> Violation | None:
        evidences = await self._collect_evidence(rx, h)
        return await judge_hypothesis(rx, h, evidences)

    async def _collect_evidence(
        self, rx: Prescription, h: Hypothesis
    ) -> list[Evidence]:
        diagnosis_text = "; ".join(d.text for d in rx.diagnosis)
        tasks = [self.knows.search_drug_label(h.drug)]

        if h.type == "off_label_use":
            tasks.append(self.knows.search_guide(diagnosis_text))
            # 超适应症 ≠ 必然违规：高值/国谈药品常有 RCT 支撑的循证用法。
            # 取临床试验 + 会议/共识证据，让证据闸门识别"有据可循"的超说明书用药，压低误报。
            if settings.enable_trial_evidence:
                tasks.append(self.knows.search_trial(f"{h.drug} {diagnosis_text}"))
            tasks.append(self.knows.search_meeting(f"{h.drug} {diagnosis_text}"))
        elif h.type == "interaction":
            for other in h.related_drugs:
                tasks.append(
                    self.knows.search_paper_en(
                        f"{h.drug} {other} drug interaction"
                    )
                )
                tasks.append(self.knows.search_drug_label(other))
        elif h.type == "contraindicated_population":
            special = "; ".join(rx.patient.special) or "special population"
            tasks.append(self.knows.search_guide(f"{h.drug} {special}"))
        elif h.type in {
            "not_first_line",
            "duration_too_long",
            "duration_too_short",
            "wrong_frequency",
            "wrong_route",
            "overdose",
        }:
            tasks.append(self.knows.search_guide(diagnosis_text))
        elif h.type == "lack_of_evidence":
            tasks.append(
                self.knows.search_paper_cn(f"{h.drug} {diagnosis_text}")
            )
            # 缺乏循证依据的核心裁决证据就是临床试验/RCT + 会议/专家共识，直接取。
            if settings.enable_trial_evidence:
                tasks.append(self.knows.search_trial(f"{h.drug} {diagnosis_text}"))
            tasks.append(self.knows.search_meeting(f"{h.drug} {diagnosis_text}"))

        results = await asyncio.gather(*tasks, return_exceptions=True)
        evidences: list[Evidence] = []
        for r in results:
            if isinstance(r, list):
                evidences.extend(r)
        return evidences
