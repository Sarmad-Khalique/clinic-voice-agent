from datetime import date

from sqlalchemy.orm import Session

from clinic_api.domain.errors import PatientNotFound
from clinic_api.models import Patient
from clinic_api.repositories import PatientRepository


class PatientService:
    def __init__(self, session: Session, *, name_match_threshold: float) -> None:
        self._patients = PatientRepository(session)
        self._threshold = name_match_threshold

    def identify(self, *, name: str, dob: date) -> Patient:
        """Find the caller by exact date of birth and approximate name (tolerates STT misspellings)."""
        patient = self._patients.find_best_match(name=name, dob=dob, min_similarity=self._threshold)
        if patient is None:
            raise PatientNotFound()
        return patient
