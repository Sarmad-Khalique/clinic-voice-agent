import enum
from datetime import date, datetime

from sqlalchemy import ForeignKey, Index, String, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from clinic_api.models.base import Base, CreatedAtMixin, str_enum

ACTIVE_SLOT_INDEX = "uq_appointments_active_slot"


class AppointmentStatus(enum.StrEnum):
    BOOKED = "booked"
    CANCELLED = "cancelled"
    COMPLETED = "completed"
    NO_SHOW = "no_show"


class Patient(CreatedAtMixin, Base):
    __tablename__ = "patients"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    dob: Mapped[date] = mapped_column(index=True)
    phone: Mapped[str] = mapped_column(String(32))


class Provider(CreatedAtMixin, Base):
    __tablename__ = "providers"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    specialty: Mapped[str] = mapped_column(String(200))


class Slot(Base):
    __tablename__ = "slots"
    __table_args__ = (Index("ix_slots_provider_start", "provider_id", "start_at", unique=True),)

    id: Mapped[int] = mapped_column(primary_key=True)
    provider_id: Mapped[int] = mapped_column(ForeignKey("providers.id"))
    start_at: Mapped[datetime] = mapped_column(index=True)
    end_at: Mapped[datetime]

    provider: Mapped[Provider] = relationship(lazy="joined")


class Appointment(CreatedAtMixin, Base):
    __tablename__ = "appointments"
    __table_args__ = (
        # A slot can hold at most one active booking. Cancelled rows don't count,
        # so a cancelled slot can be booked again.
        Index(
            ACTIVE_SLOT_INDEX,
            "slot_id",
            unique=True,
            postgresql_where=text("status = 'booked'"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"), index=True)
    slot_id: Mapped[int] = mapped_column(ForeignKey("slots.id"))
    status: Mapped[AppointmentStatus] = mapped_column(
        str_enum(AppointmentStatus), default=AppointmentStatus.BOOKED
    )
    cancelled_at: Mapped[datetime | None]

    slot: Mapped[Slot] = relationship(lazy="joined")
