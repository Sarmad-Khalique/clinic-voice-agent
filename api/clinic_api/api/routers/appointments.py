from fastapi import APIRouter, status

from clinic_api.api.dependencies import Bookings, ClinicTz
from clinic_api.api.schemas import AppointmentOut, BookAppointmentIn

router = APIRouter(prefix="/appointments", tags=["appointments"])


@router.post("", status_code=status.HTTP_201_CREATED, response_model=AppointmentOut)
def book_appointment(body: BookAppointmentIn, bookings: Bookings, tz: ClinicTz) -> AppointmentOut:
    """Book a slot. Retrying with the same `idempotency_key` returns the same appointment.

    Errors: 404 patient_not_found / slot_not_found, 409 slot_unavailable,
    422 idempotency_key_reused.
    """
    appointment = bookings.book(
        patient_id=body.patient_id, slot_id=body.slot_id, idempotency_key=body.idempotency_key
    )
    return AppointmentOut.from_entity(appointment, tz)
