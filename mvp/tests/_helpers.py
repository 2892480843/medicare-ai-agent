"""Shared test helpers (pure stdlib — no pytest)."""
from __future__ import annotations

import os
import tempfile

from app.models.prescription import (
    Diagnosis, Medication, Patient, PatientLabs, Prescription,
)


def make_rx(
    case_id: str = "TEST-1",
    *,
    age: int = 60,
    gender: str = "M",
    special: list[str] | None = None,
    egfr: float | None = None,
    cr: float | None = None,
    dx: str = "测试诊断",
    icd: str = "R69",
    meds: list[tuple] | None = None,
    co_meds: list[tuple] | None = None,
) -> Prescription:
    """Build a Prescription. meds entries: (name, dose, freq, route, dur)."""
    medications: list[Medication] = []
    for m in meds or [("阿奇霉素片", "0.5g", "qd", "po", 7)]:
        medications.append(Medication(
            name_cn=m[0], dose=m[1], frequency=m[2], route=m[3], duration_days=m[4],
        ))
    for m in co_meds or []:
        medications.append(Medication(
            name_cn=m[0], dose=m[1], frequency=m[2], route=m[3], duration_days=m[4],
        ))
    return Prescription(
        case_id=case_id,
        source="batch",
        patient=Patient(
            age=age, gender=gender, special=special or [],
            labs=PatientLabs(eGFR=egfr, creatinine_umol_l=cr),
        ),
        diagnosis=[Diagnosis(icd10=icd, text=dx)],
        medications=medications,
    )


def temp_store_path() -> str:
    fd, path = tempfile.mkstemp(suffix=".json", prefix="audit_test_")
    os.close(fd)
    return path
