import enum
from datetime import datetime

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from clinic_api.models.base import Base, CreatedAtMixin, str_enum, utcnow


class CallDirection(enum.StrEnum):
    INBOUND = "inbound"
    OUTBOUND = "outbound"


class CallOutcome(enum.StrEnum):
    BOOKED = "booked"
    MESSAGE_TAKEN = "message_taken"
    NO_ACTION = "no_action"
    INCOMPLETE = "incomplete"


class TurnRole(enum.StrEnum):
    USER = "user"
    ASSISTANT = "assistant"


class Call(Base):
    __tablename__ = "calls"

    id: Mapped[int] = mapped_column(primary_key=True)
    direction: Mapped[CallDirection] = mapped_column(
        str_enum(CallDirection), default=CallDirection.INBOUND
    )
    from_number: Mapped[str | None] = mapped_column(String(32))
    to_number: Mapped[str | None] = mapped_column(String(32))
    started_at: Mapped[datetime] = mapped_column(default=utcnow)
    ended_at: Mapped[datetime | None]
    outcome: Mapped[CallOutcome | None] = mapped_column(str_enum(CallOutcome))


class CallTurn(CreatedAtMixin, Base):
    __tablename__ = "call_turns"

    id: Mapped[int] = mapped_column(primary_key=True)
    call_id: Mapped[int] = mapped_column(ForeignKey("calls.id"), index=True)
    role: Mapped[TurnRole] = mapped_column(str_enum(TurnRole))
    text: Mapped[str] = mapped_column(Text)
    e2e_latency_ms: Mapped[int | None]
    llm_ttft_ms: Mapped[int | None]
    tts_ttfb_ms: Mapped[int | None]


class Message(CreatedAtMixin, Base):
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    call_id: Mapped[int | None] = mapped_column(ForeignKey("calls.id"), index=True)
    patient_id: Mapped[int | None] = mapped_column(ForeignKey("patients.id"))
    name: Mapped[str] = mapped_column(String(200))
    phone: Mapped[str] = mapped_column(String(32))
    note: Mapped[str] = mapped_column(Text)
