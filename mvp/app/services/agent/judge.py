import json
from typing import get_args

from app.models.audit import Hypothesis, Violation, ViolationType
from app.models.evidence import Evidence
from app.models.prescription import Prescription
from app.prompts.judge import JUDGE_PROMPT
from app.utils.llm import llm_complete_json

_VALID_TYPES = set(get_args(ViolationType))


async def judge_hypothesis(
    rx: Prescription,
    hypothesis: Hypothesis,
    evidences: list[Evidence],
) -> Violation | None:
    evidence_payload = json.dumps(
        [
            {"index": i, **e.model_dump(exclude={"raw"})}
            for i, e in enumerate(evidences)
        ],
        ensure_ascii=False,
        indent=2,
    )
    prompt = JUDGE_PROMPT.format(
        prescription=rx.model_dump_json(indent=2),
        hypothesis=hypothesis.model_dump_json(indent=2),
        evidences=evidence_payload,
    )
    data = await llm_complete_json(prompt)

    if not data.get("is_violation"):
        return None

    used_indices = data.get("used_evidence_indices", [])
    cited = [evidences[i] for i in used_indices if 0 <= i < len(evidences)]

    # The judge may correct a mislabeled hypothesis type when the evidence
    # supports a different violation type; fall back to the hypothesis type if
    # the value is missing or not a recognised ViolationType.
    corrected = data.get("corrected_type")
    final_type = corrected if corrected in _VALID_TYPES else hypothesis.type

    return Violation(
        type=final_type,
        drug=hypothesis.drug,
        description=data.get("description", hypothesis.description),
        severity=data.get("severity", "medium"),
        verdict=data.get("verdict", "violation"),
        reasoning_chain=data.get("reasoning_chain", []),
        evidences=cited,
        suggested_action=data.get("suggested_action", "复核处方"),
        estimated_amount_cny=data.get("estimated_amount_cny"),
    )
