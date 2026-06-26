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
    # 真实临床文本常缺人口学信息：age=None / gender="U" 表示未提供，不应让整次稽核失败。
    age: int | None = Field(default=None, ge=0, le=120)
    gender: Literal["M", "F", "U"] = "U"
    special: list[str] = Field(default_factory=list)
    labs: PatientLabs = Field(default_factory=PatientLabs)

    @field_validator("age", mode="before")
    @classmethod
    def _coerce_age(cls, v):
        if v is None or v == "":
            return None
        if isinstance(v, int):
            return v
        m = re.search(r"\d+", str(v))   # "28岁" → 28
        return int(m.group()) if m else None

    @field_validator("gender", mode="before")
    @classmethod
    def _coerce_gender(cls, v):
        s = str(v).strip().upper() if v is not None else ""
        if s in ("M", "MALE", "男"):
            return "M"
        if s in ("F", "FEMALE", "女"):
            return "F"
        return "U"   # 未知/未提供

    @field_validator("special", mode="before")
    @classmethod
    def _coerce_special(cls, v):
        if v is None:
            return []
        if isinstance(v, str):
            return [v] if v.strip() else []
        return list(v)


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
