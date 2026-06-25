import json

from app.models.audit import Violation
from app.models.prescription import Prescription
from app.prompts.critique import CRITIQUE_PROMPT
from app.utils.llm import llm_complete_json


async def self_critique(
    rx: Prescription, violations: list[Violation]
) -> list[Violation]:
    if not violations:
        return violations

    payload = json.dumps(
        [
            {"index": i, **v.model_dump(exclude={"evidences"})}
            for i, v in enumerate(violations)
        ],
        ensure_ascii=False,
        indent=2,
    )
    prompt = CRITIQUE_PROMPT.format(
        prescription=rx.model_dump_json(indent=2),
        violations=payload,
    )
    data = await llm_complete_json(prompt)

    keep = data.get("keep_indices", list(range(len(violations))))
    downgrades = {int(k): v for k, v in data.get("downgrades", {}).items()}

    result: list[Violation] = []
    for i in keep:
        if not (0 <= i < len(violations)):
            continue
        v = violations[i]
        if i in downgrades:
            v.verdict = "needs_review"
            v.reasoning_chain.append(f"自我校验降级: {downgrades[i]}")
        result.append(v)
    return result
