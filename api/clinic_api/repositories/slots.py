from datetime import datetime, time

from sqlalchemy import Time, cast, func, select

from clinic_api.domain.errors import SlotNotFound
from clinic_api.models import Appointment, AppointmentStatus, Slot
from clinic_api.repositories.base import EntityRepository


class SlotRepository(EntityRepository[Slot]):
    model = Slot
    not_found = SlotNotFound

    def find_unbooked(
        self,
        *,
        starts_from: datetime,
        starts_before: datetime,
        local_tz: str,
        limit: int,
        provider_id: int | None = None,
        earliest_local: time | None = None,
        latest_local: time | None = None,
    ) -> list[Slot]:
        """Slots with no active booking, earliest first.

        `earliest_local <= local start time < latest_local`, evaluated in `local_tz`.
        """
        booked = select(Appointment.slot_id).where(Appointment.status == AppointmentStatus.BOOKED)
        stmt = select(Slot).where(
            Slot.start_at >= starts_from,
            Slot.start_at < starts_before,
            Slot.id.not_in(booked),
        )
        if provider_id is not None:
            stmt = stmt.where(Slot.provider_id == provider_id)
        local_time = cast(func.timezone(local_tz, Slot.start_at), Time)
        if earliest_local is not None:
            stmt = stmt.where(local_time >= earliest_local)
        if latest_local is not None:
            stmt = stmt.where(local_time < latest_local)
        stmt = stmt.order_by(Slot.start_at, Slot.provider_id).limit(limit)
        return list(self.session.scalars(stmt))
