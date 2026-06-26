import uuid

from pydantic import ValidationError

from app.core.exceptions import LLMError
from app.core.logger import logger
from app.models.prescription import Prescription
from app.prompts.parser import PARSER_PROMPT
from app.utils.llm import llm_complete_json

_MAX_ATTEMPTS = 2  # LLM output is stochastic; one retry usually fixes a stray validation miss


async def parse_text(text: str, case_id: str | None = None) -> Prescription:
    """Parse free-text prescription / clinical note into a structured Prescription.

    The LLM occasionally emits a field that slips past the model's coercion
    validators (e.g. an unexpected enum value). Since output is stochastic, we
    retry once; if it still won't validate we raise LLMError so the caller falls
    back to the heuristic parser instead of failing the whole audit.
    """
    prompt = PARSER_PROMPT.format(text=text)
    last_err: Exception | None = None
    for attempt in range(_MAX_ATTEMPTS):
        try:
            data = await llm_complete_json(prompt)  # raises LLMError on transient/JSON errors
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
        except ValidationError as e:
            last_err = e
            logger.warning(f"[parser] attempt {attempt + 1} validation failed: {e}")
        except LLMError as e:
            last_err = e
            logger.warning(f"[parser] attempt {attempt + 1} LLM error: {e}")
    raise LLMError(f"处方解析在 {_MAX_ATTEMPTS} 次尝试后仍失败: {last_err}")
