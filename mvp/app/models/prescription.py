from typing import Literal

from pydantic import BaseModel, Field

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
    icd10: str
    text: str
    order: int = 0


class Medication(BaseModel):
    name_cn: str
    name_en: str | None = None
    atc_code: str | None = None
    spec: str | None = None
    dose: str
    frequency: Frequency
    route: Route
    duration_days: int = Field(ge=0)
    total_amount: float | None = None


class Prescription(BaseModel):
    case_id: str
    patient: Patient
    diagnosis: list[Diagnosis]
    medications: list[Medication]
    source: Literal["manual", "his", "batch", "ocr"] = "manual"
