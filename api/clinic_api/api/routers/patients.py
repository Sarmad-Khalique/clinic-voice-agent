from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query

from clinic_api.api.dependencies import Patients
from clinic_api.api.schemas import PatientOut

router = APIRouter(prefix="/patients", tags=["patients"])


@router.get("/lookup", response_model=PatientOut)
def lookup_patient(
    name: Annotated[str, Query(min_length=1)], dob: date, patients: Patients
) -> PatientOut:
    """Identify a caller. 404 `patient_not_found` if nobody matches."""
    return PatientOut.model_validate(patients.identify(name=name, dob=dob))
