"""HTTP request/response shapes and the mapping from entities to responses.

Entities never leave the API as-is; they are always mapped to one of these models.
"""

from datetime import date, datetime
from typing import Self
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, field_validator

from clinic_api.domain.phone import normalize_phone
from clinic_api.models import (
    Appointment,
    AppointmentStatus,
    CallDirection,
    CallOutcome,
    Slot,
    TurnRole,
)


def to_local_iso(moment: datetime, tz: ZoneInfo) -> str:
    """e.g. 2026-12-03T09:00:00-05:00 — what the agent reads out to the caller."""
    return moment.astimezone(tz).isoformat()


# --- responses -----------------------------------------------------------------------


class PatientOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    dob: date
    phone: str


class ProviderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    specialty: str


class SlotOut(BaseModel):
    id: int
    provider_id: int
    provider_name: str
    start_at: datetime
    end_at: datetime
    start_local: str

    @classmethod
    def from_entity(cls, slot: Slot, tz: ZoneInfo) -> Self:
        return cls(
            id=slot.id,
            provider_id=slot.provider_id,
            provider_name=slot.provider.name,
            start_at=slot.start_at,
            end_at=slot.end_at,
            start_local=to_local_iso(slot.start_at, tz),
        )


class AppointmentOut(BaseModel):
    id: int
    patient_id: int
    slot_id: int
    status: AppointmentStatus
    provider_id: int
    provider_name: str
    start_at: datetime
    end_at: datetime
    start_local: str

    @classmethod
    def from_entity(cls, appointment: Appointment, tz: ZoneInfo) -> Self:
        slot = SlotOut.from_entity(appointment.slot, tz)
        return cls(
            id=appointment.id,
            patient_id=appointment.patient_id,
            slot_id=appointment.slot_id,
            status=appointment.status,
            **slot.model_dump(
                include={"provider_id", "provider_name", "start_at", "end_at", "start_local"}
            ),
        )


class CallOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    direction: CallDirection
    from_number: str | None
    to_number: str | None
    started_at: datetime
    ended_at: datetime | None
    outcome: CallOutcome | None


class LatencyStatsOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    turns: int  # agent turns that have this measurement
    median: int | None
    p95: int | None


class LatencyReportOut(BaseModel):
    """Per-turn latency in milliseconds. e2e: caller stops -> agent audio starts."""

    model_config = ConfigDict(from_attributes=True)

    e2e_latency_ms: LatencyStatsOut
    llm_ttft_ms: LatencyStatsOut
    tts_ttfb_ms: LatencyStatsOut


class CreatedOut(BaseModel):
    id: int


# --- requests ------------------------------------------------------------------------


class BookAppointmentIn(BaseModel):
    patient_id: int
    slot_id: int
    idempotency_key: str = Field(min_length=1, max_length=200)


class StartCallIn(BaseModel):
    direction: CallDirection = CallDirection.INBOUND
    from_number: str | None = Field(default=None, max_length=32)
    to_number: str | None = Field(default=None, max_length=32)


class TurnIn(BaseModel):
    role: TurnRole
    text: str
    e2e_latency_ms: int | None = Field(default=None, ge=0)
    llm_ttft_ms: int | None = Field(default=None, ge=0)
    tts_ttfb_ms: int | None = Field(default=None, ge=0)


class EndCallIn(BaseModel):
    outcome: CallOutcome


class MessageIn(BaseModel):
    call_id: int | None = None
    patient_id: int | None = None
    name: str = Field(min_length=1, max_length=200)
    phone: str = Field(min_length=1, max_length=32)
    note: str = Field(min_length=1)

    @field_validator("phone")
    @classmethod
    def _valid_phone(cls, value: str) -> str:
        normalized = normalize_phone(value)
        if normalized is None:
            raise ValueError("not a valid phone number")
        return normalized
