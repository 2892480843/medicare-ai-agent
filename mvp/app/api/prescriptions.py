from fastapi import APIRouter
from pydantic import BaseModel

from app.models.prescription import Prescription
from app.services.parser.prescription import parse_text

router = APIRouter(prefix="/prescriptions", tags=["prescriptions"])


class ParseRequest(BaseModel):
    text: str
    case_id: str | None = None


@router.post("/parse", response_model=Prescription)
async def parse(req: ParseRequest) -> Prescription:
    return await parse_text(req.text, case_id=req.case_id)
