"""Load 黄金集 CSV into Prescription objects."""
from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

from app.models.prescription import (
    Diagnosis, Medication, Patient, PatientLabs, Prescription,
)


@dataclass
class GoldenCase:
    prescription: Prescription
    expected_outcome: str           # violation | compliant | suspicious
    expected_violation_type: str    # off_label_use | ... | none
    expected_severity: str          # high | medium | low | none
    expected_evidence_sources: list[str]
    notes: str


def _safe_float(x: str) -> float | None:
    x = (x or "").strip()
    if not x:
        return None
    try:
        return float(x)
    except ValueError:
        return None


def _parse_co_meds(s: str) -> list[Medication]:
    if not s or s.strip().lower() == "none":
        return []
    out: list[Medication] = []
    for chunk in s.split(";"):
        parts = [p.strip() for p in chunk.strip().split("|")]
        if len(parts) < 5:
            continue
        try:
            out.append(Medication(
                name_cn=parts[0], dose=parts[1],
                frequency=parts[2], route=parts[3],
                duration_days=int(parts[4]),
            ))
        except Exception:
            continue
    return out


def row_to_case(row: dict) -> GoldenCase:
    special = (
        []
        if row["patient_special"].strip().lower() == "none"
        else [s.strip() for s in row["patient_special"].split(";") if s.strip()]
    )
    patient = Patient(
        age=int(row["patient_age"]),
        gender=row["patient_gender"],
        special=special,
        labs=PatientLabs(
            creatinine_umol_l=_safe_float(row.get("patient_cr_umol_l", "")),
            eGFR=_safe_float(row.get("patient_egfr", "")),
            alt=_safe_float(row.get("patient_alt", "")),
        ),
    )
    diagnosis = [Diagnosis(
        icd10=row["diagnosis_icd10"], text=row["diagnosis_text"],
    )]
    primary = Medication(
        name_cn=row["drug_name"], dose=row["drug_dose"],
        frequency=row["drug_freq"], route=row["drug_route"],
        duration_days=int(row["drug_duration_days"]),
    )
    meds = [primary] + _parse_co_meds(row.get("co_medications", ""))

    sources = (row.get("expected_evidence_sources") or "").split(";")
    sources = [s.strip() for s in sources if s.strip()]

    return GoldenCase(
        prescription=Prescription(
            case_id=row["case_id"],
            patient=patient,
            diagnosis=diagnosis,
            medications=meds,
            source="batch",
        ),
        expected_outcome=row["expected_outcome"],
        expected_violation_type=row["expected_violation_type"],
        expected_severity=row["expected_severity"],
        expected_evidence_sources=sources,
        notes=row.get("notes", ""),
    )


def load_golden(path: str | Path) -> list[GoldenCase]:
    cases: list[GoldenCase] = []
    with open(path, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            try:
                cases.append(row_to_case(row))
            except Exception as e:
                print(f"[skip] {row.get('case_id', '?')}: {e}")
    return cases
