import uuid

from app.models.prescription import Prescription
from app.prompts.parser import PARSER_PROMPT
from app.utils.llm import llm_complete_json


async def parse_text(text: str, case_id: str | None = None) -> Prescription:
    """Parse free-text prescription / clinical note into structured Prescription."""
    prompt = PARSER_PROMPT.format(text=text)
    data = await llm_complete_json(prompt)
    # Be defensive about LLMs that return explicit nulls for optional fields.
    if not data.get("case_id"):
        data["case_id"] = case_id or f"AUTO-{uuid.uuid4().hex[:8].upper()}"
    if not data.get("source"):
        data["source"] = "manual"
    # Drop null-valued optional medication fields that some LLMs emit.
    for med in data.get("medications", []) or []:
        for k in ("name_en", "atc_code", "spec", "total_amount"):
            if med.get(k) is None:
                med.pop(k, None)
    return Prescription(**data)
