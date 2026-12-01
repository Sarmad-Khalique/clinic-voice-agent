from collections.abc import Callable
from datetime import datetime

from sqlalchemy.orm import Session

from clinic_api.models import (
    Call,
    CallDirection,
    CallOutcome,
    CallTurn,
    Message,
    TurnRole,
)
from clinic_api.models.base import utcnow
from clinic_api.repositories import (
    CallRepository,
    CallTurnRepository,
    MessageRepository,
    PatientRepository,
)


class CallService:
    """Call lifecycle and per-turn metrics."""

    def __init__(self, session: Session, *, clock: Callable[[], datetime] = utcnow) -> None:
        self._session = session
        self._calls = CallRepository(session)
        self._turns = CallTurnRepository(session)
        self._clock = clock

    def start(
        self,
        *,
        direction: CallDirection = CallDirection.INBOUND,
        from_number: str | None = None,
        to_number: str | None = None,
    ) -> Call:
        call = self._calls.add(
            Call(direction=direction, from_number=from_number, to_number=to_number)
        )
        self._session.commit()
        return call

    def log_turn(
        self,
        *,
        call_id: int,
        role: TurnRole,
        text: str,
        e2e_latency_ms: int | None = None,
        llm_ttft_ms: int | None = None,
        tts_ttfb_ms: int | None = None,
    ) -> CallTurn:
        self._calls.require(call_id)
        turn = self._turns.add(
            CallTurn(
                call_id=call_id,
                role=role,
                text=text,
                e2e_latency_ms=e2e_latency_ms,
                llm_ttft_ms=llm_ttft_ms,
                tts_ttfb_ms=tts_ttfb_ms,
            )
        )
        self._session.commit()
        return turn

    def end(self, *, call_id: int, outcome: CallOutcome) -> Call:
        call = self._calls.require(call_id)
        call.outcome = outcome
        call.ended_at = self._clock()
        self._session.commit()
        return call


class MessageService:
    """Callback messages, e.g. when the caller can't be identified."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._messages = MessageRepository(session)
        self._calls = CallRepository(session)
        self._patients = PatientRepository(session)

    def take(
        self,
        *,
        name: str,
        phone: str,
        note: str,
        call_id: int | None = None,
        patient_id: int | None = None,
    ) -> Message:
        if call_id is not None:
            self._calls.require(call_id)
        if patient_id is not None:
            self._patients.require(patient_id)
        message = self._messages.add(
            Message(name=name, phone=phone, note=note, call_id=call_id, patient_id=patient_id)
        )
        self._session.commit()
        return message
