from collections.abc import Callable
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from clinic_api.domain.errors import InvalidDateRange, SlotUnavailable
from clinic_api.models import Appointment, Slot
from clinic_api.models.base import utcnow
from clinic_api.repositories import AppointmentRepository, PatientRepository, SlotRepository
from clinic_api.services.idempotency import IdempotencyGuard

Clock = Callable[[], datetime]


class SlotService:
    def __init__(
        self, session: Session, *, tz: ZoneInfo, max_results: int, clock: Clock = utcnow
    ) -> None:
        self._slots = SlotRepository(session)
        self._tz = tz
        self._max_results = max_results
        self._clock = clock

    def find_available(
        self,
        *,
        start_date: date,
        end_date: date,
        provider_id: int | None = None,
        earliest: time | None = None,
        latest: time | None = None,
    ) -> list[Slot]:
        """Free future slots between two clinic-local dates (inclusive), earliest first.

        `earliest`/`latest` bound the clinic-local start time: earliest <= start < latest.
        """
        if end_date < start_date:
            raise InvalidDateRange()
        day_start = datetime.combine(start_date, time.min, tzinfo=self._tz)
        return self._slots.find_unbooked(
            starts_from=max(day_start, self._clock()),
            starts_before=datetime.combine(end_date + timedelta(days=1), time.min, tzinfo=self._tz),
            local_tz=self._tz.key,
            limit=self._max_results,
            provider_id=provider_id,
            earliest_local=earliest,
            latest_local=latest,
        )


class BookingService:
    BOOK = "book_appointment"

    def __init__(self, session: Session, *, clock: Clock = utcnow) -> None:
        self._session = session
        self._patients = PatientRepository(session)
        self._slots = SlotRepository(session)
        self._appointments = AppointmentRepository(session)
        self._idempotency = IdempotencyGuard(session)
        self._clock = clock

    def book(self, *, patient_id: int, slot_id: int, idempotency_key: str) -> Appointment:
        """Book a slot. Safe to retry.

        - Same key, same request -> the same appointment, never a second one.
        - Different callers, same slot -> exactly one wins (database unique index);
          the other gets SlotUnavailable.
        """
        payload = {"patient_id": patient_id, "slot_id": slot_id}
        previous_id = self._idempotency.previous_result(
            key=idempotency_key, operation=self.BOOK, payload=payload
        )
        if previous_id is not None:
            return self._appointments.require(previous_id)

        self._patients.require(patient_id)
        slot = self._slots.require(slot_id)
        if slot.start_at <= self._clock():
            raise SlotUnavailable()

        appointment = self._appointments.add_booking(patient_id=patient_id, slot_id=slot_id)
        self._idempotency.remember(
            key=idempotency_key, operation=self.BOOK, payload=payload, resource_id=appointment.id
        )
        self._session.commit()
        return appointment
