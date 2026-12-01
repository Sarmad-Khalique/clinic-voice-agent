from sqlalchemy.exc import IntegrityError

from clinic_api.domain.errors import AppointmentNotFound, SlotUnavailable
from clinic_api.models import ACTIVE_SLOT_INDEX, Appointment
from clinic_api.repositories.base import EntityRepository


def _violated_constraint(exc: IntegrityError) -> str | None:
    diag = getattr(exc.orig, "diag", None)
    return getattr(diag, "constraint_name", None)


class AppointmentRepository(EntityRepository[Appointment]):
    model = Appointment
    not_found = AppointmentNotFound

    def add_booking(self, *, patient_id: int, slot_id: int) -> Appointment:
        """Insert an active booking. The database's partial unique index is the final
        guard against double-booking; its violation becomes a domain SlotUnavailable."""
        try:
            with self.session.begin_nested():
                return self.add(Appointment(patient_id=patient_id, slot_id=slot_id))
        except IntegrityError as exc:
            if _violated_constraint(exc) == ACTIVE_SLOT_INDEX:
                raise SlotUnavailable() from exc
            raise
