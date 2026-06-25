from app.models.audit import Hypothesis
from app.models.prescription import Prescription
from app.prompts.hypothesis import HYPOTHESIS_PROMPT
from app.utils.llm import llm_complete_json


async def generate_hypotheses(rx: Prescription) -> list[Hypothesis]:
    prompt = HYPOTHESIS_PROMPT.format(
        prescription=rx.model_dump_json(indent=2)
    )
    data = await llm_complete_json(prompt)
    items = data.get("hypotheses", []) or []
    result: list[Hypothesis] = []
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        if not item.get("id"):
            item["id"] = f"H{i + 1}"
        # some LLMs return null for optional fields
        if item.get("related_drugs") is None:
            item["related_drugs"] = []
        try:
            result.append(Hypothesis(**item))
        except Exception:
            continue
    return result
