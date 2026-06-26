import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator

_FREQS = {"qd", "bid", "tid", "qid", "qn", "qod", "prn",
          "q2h", "q4h", "q6h", "q8h", "q12h", "qw"}
_ROUTES = {"po", "iv", "im", "sc", "topical", "inhale", "sublingual", "other"}

Route = Literal[
    "po", "iv", "im", "sc", "topical", "inhale", "sublingual", "other"
]
Frequency = Literal[
    "qd", "bid", "tid", "qid", "qn", "qod", "prn",
    "q2h", "q4h", "q6h", "q8h", "q12h", "qw",
]


class PatientLabs(BaseModel):
    creatinine_umol_l: float | None = None
    eGFR: float | None = None
    alt: float | None = None
    ast: float | None = None
    weight_kg: float | None = None
    potassium_mmol_l: float | None = None


class Patient(BaseModel):
    age: int = Field(ge=0, le=120)
    gender: Literal["M", "F"]
    special: list[str] = Field(default_factory=list)
    labs: PatientLabs = Field(default_factory=PatientLabs)


class Diagnosis(BaseModel):
    icd10: str = "R69"
    text: str = ""
    order: int = 0

    @field_validator("icd10", mode="before")
    @classmethod
    def _coerce_icd10(cls, v):
        # LLM sometimes omits the code → null; default to R69 (未特指)
        return str(v) if v else "R69"

    @field_validator("text", mode="before")
    @classmethod
    def _coerce_text(cls, v):
        return "" if v is None else str(v)


class Medication(BaseModel):
    name_cn: str
    name_en: str | None = None
    atc_code: str | None = None
    spec: str | None = None
    dose: str = ""
    frequency: Frequency = "qd"
    route: Route = "po"
    duration_days: int = Field(default=0, ge=0)
    total_amount: float | None = None

    @field_validator("dose", mode="before")
    @classmethod
    def _coerce_dose(cls, v):
        # LLM may return a number (500) → require str
        return "" if v is None else str(v)

    @field_validator("duration_days", mode="before")
    @classmethod
    def _coerce_duration(cls, v):
        if isinstance(v, str):
            m = re.search(r"\d+", v)  # "5天" → 5
            return int(m.group()) if m else 0
        return 0 if v is None else v

    @field_validator("frequency", mode="before")
    @classmethod
    def _coerce_freq(cls, v):
        s = str(v).strip().lower() if v is not None else "qd"
        return s if s in _FREQS else "qd"

    @field_validator("route", mode="before")
    @classmethod
    def _coerce_route(cls, v):
        s = str(v).strip().lower() if v is not None else "po"
        return s if s in _ROUTES else "po"


class Prescription(BaseModel):
    case_id: str
    patient: Patient
    diagnosis: list[Diagnosis]
    medications: list[Medication]
    source: Literal["manual", "his", "batch", "ocr"] = "manual"
