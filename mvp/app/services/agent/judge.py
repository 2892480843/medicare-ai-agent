import json
from typing import get_args

from app.models.audit import Hypothesis, Violation, ViolationType
from app.models.evidence import Evidence
from app.models.prescription import Prescription
from app.prompts.judge import JUDGE_PROMPT
from app.utils.llm import llm_complete_json

_VALID_TYPES = set(get_args(ViolationType))

# LLMs (e.g. DeepSeek) sometimes emit out-of-enum severities like "critical" or
# Chinese labels; normalise so a stray value never drops a real violation.
_SEVERITY_ALIASES = {
    "critical": "high", "severe": "high", "严重": "high", "高": "high",
    "moderate": "medium", "中": "medium", "中度": "medium",
    "mild": "low", "minor": "low", "低": "low", "轻": "low", "轻度": "low",
}


def _norm_severity(v) -> str:
    s = str(v or "").strip().lower()
    s = _SEVERITY_ALIASES.get(s, s)
    return s if s in {"low", "medium", "high"} else "medium"


def _norm_verdict(v) -> str:
    s = str(v or "").strip().lower()
    return s if s in {"violation", "suspicious", "compliant", "needs_review"} else "violation"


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
        severity=_norm_severity(data.get("severity")),
        verdict=_norm_verdict(data.get("verdict")),
        reasoning_chain=data.get("reasoning_chain", []),
        evidences=cited,
        suggested_action=data.get("suggested_action", "复核处方"),
        estimated_amount_cny=data.get("estimated_amount_cny"),
    )
