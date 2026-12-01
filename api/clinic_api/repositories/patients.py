from datetime import date

from sqlalchemy import func, select

from clinic_api.domain.errors import PatientNotFound
from clinic_api.models import Patient
from clinic_api.repositories.base import EntityRepository


class PatientRepository(EntityRepository[Patient]):
    model = Patient
    not_found = PatientNotFound

    def find_best_match(self, *, name: str, dob: date, min_similarity: float) -> Patient | None:
        """Exact date of birth, then the closest name by pg_trgm similarity."""
        score = func.similarity(Patient.name, name)
        stmt = (
            select(Patient)
            .where(Patient.dob == dob, score >= min_similarity)
            .order_by(score.desc(), Patient.id)
            .limit(1)
        )
        return self.session.scalars(stmt).first()
