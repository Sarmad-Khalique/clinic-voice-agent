"""What each LLM tool actually does. Plain async Python: no LiveKit, no HTTP details.

Every method returns a short instruction-style sentence for the LLM, which turns it into
speech. Guards live here, in code, rather than in the prompt:
- bookings always use the caller verified in this call, never a patient the LLM names;
- only slots offered in this call can be booked;
- identification attempts are capped.
"""

from datetime import date, time
from typing import Protocol

from clinic_agent.clients.tools_api import (
    Appointment,
    Patient,
    Slot,
    SlotUnavailable,
    ToolsApiUnavailable,
)
from clinic_agent.phone import normalize_phone
from clinic_agent.speech import spoken_datetime
from clinic_agent.state import CallState

SYSTEM_DOWN = "The clinic system is not responding. Apologise and offer to take a message."


class ToolsApi(Protocol):
    """The part of the tools API the receptionist needs (satisfied by ToolsApiClient)."""

    async def find_patient(self, *, name: str, dob: date) -> Patient | None: ...

    async def available_slots(
        self,
        *,
        start_date: date,
        end_date: date,
        provider_id: int | None = None,
        earliest: time | None = None,
        latest: time | None = None,
    ) -> list[Slot]: ...

    async def book(self, *, patient_id: int, slot_id: int, idempotency_key: str) -> Appointment: ...

    async def take_message(
        self,
        *,
        name: str,
        phone: str,
        note: str,
        call_id: int | None = None,
        patient_id: int | None = None,
    ) -> int: ...


def _describe(slot: Slot) -> str:
    return f"{spoken_datetime(slot.start_local)} with {slot.provider_name}"


class ReceptionistActions:
    def __init__(
        self, api: ToolsApi, state: CallState, *, max_identification_attempts: int
    ) -> None:
        self._api = api
        self._state = state
        self._max_attempts = max_identification_attempts

    async def identify(self, *, full_name: str, date_of_birth: str) -> str:
        state = self._state
        if state.patient is not None:
            return f"The caller is already verified as {state.patient.name}."
        if state.failed_identifications >= self._max_attempts:
            return "Verification attempts are used up. Do not try again; offer to take a message."
        try:
            dob = date.fromisoformat(date_of_birth)
        except ValueError:
            return "That is not a valid date of birth. Ask the caller to say it again."

        try:
            patient = await self._api.find_patient(name=full_name, dob=dob)
        except ToolsApiUnavailable:
            return SYSTEM_DOWN

        if patient is None:
            state.failed_identifications += 1
            if state.failed_identifications >= self._max_attempts:
                return (
                    "No matching patient, and that was the last attempt. "
                    "Offer to take a message so staff can call back."
                )
            return (
                f"No matching patient (attempt {state.failed_identifications} of "
                f"{self._max_attempts}). Ask the caller to repeat their full name, spelling "
                "their last name, and their date of birth."
            )

        state.patient = patient
        return f"Verified: {patient.name}. Any booking in this call will be for this patient."

    async def find_slots(
        self,
        *,
        start_date: str,
        end_date: str | None = None,
        doctor_id: int | None = None,
        earliest_time: str | None = None,
        latest_time: str | None = None,
    ) -> str:
        try:
            start = date.fromisoformat(start_date)
            end = date.fromisoformat(end_date) if end_date else start
        except ValueError:
            return "Invalid date. Use YYYY-MM-DD and ask the caller to clarify the day."
        try:
            earliest = time.fromisoformat(earliest_time) if earliest_time else None
            latest = time.fromisoformat(latest_time) if latest_time else None
        except ValueError:
            return "Invalid time. Use 24-hour HH:MM, for example 14:00."

        try:
            slots = await self._api.available_slots(
                start_date=start,
                end_date=end,
                provider_id=doctor_id,
                earliest=earliest,
                latest=latest,
            )
        except ToolsApiUnavailable:
            return SYSTEM_DOWN

        if not slots:
            return "No free slots in that window. Suggest a different day or time."
        self._state.offered_slots.update({s.id: s for s in slots})
        options = "\n".join(f"Slot {s.id}: {_describe(s)}" for s in slots)
        return (
            f"{options}\nOffer these times to the caller (without the slot numbers). "
            "Book only after they clearly confirm one."
        )

    async def book(self, *, slot_id: int, caller_turn: int) -> str:
        """Two-step: the first call for a slot reads it back; a call for the same slot on a
        later caller turn (after they said yes) books it. Enforced here, not in the prompt.

        `caller_turn` is how many times the caller has spoken so far in this call.
        """
        state = self._state
        if state.patient is None:
            return "Not booked: verify the caller's full name and date of birth first."
        slot = state.offered_slots.get(slot_id)
        if slot is None:
            return f"Not booked: slot {slot_id} was not offered in this call. Look up free slots first."

        pending = state.pending_confirmation
        if pending is None or pending[0] != slot_id:
            state.pending_confirmation = (slot_id, caller_turn)
            return (
                f"Not booked yet. Read this back to the caller: {_describe(slot)}, and ask them to "
                f"confirm. Only if they say yes, call book_appointment again with slot {slot_id}."
            )
        if caller_turn <= pending[1]:
            return "Not booked yet: wait for the caller to answer the read-back before booking."

        try:
            appointment = await self._api.book(
                patient_id=state.patient.id,
                slot_id=slot_id,
                idempotency_key=state.booking_key(slot_id),
            )
        except SlotUnavailable:
            state.pending_confirmation = None
            state.offered_slots.pop(slot_id, None)
            return "Not booked: that slot was just taken. Apologise and offer the other times."
        except ToolsApiUnavailable:
            # Keep the confirmation: if the caller asks to try again, no second yes is needed.
            return SYSTEM_DOWN

        state.pending_confirmation = None
        state.booked.append(appointment)
        return (
            f"Booked: {_describe(appointment)} for {state.patient.name}. "
            "Confirm the day, time and doctor to the caller."
        )

    async def take_message(self, *, name: str, note: str, phone: str | None = None) -> str:
        state = self._state
        if phone:
            callback_number = normalize_phone(phone)
            if callback_number is None:
                return (
                    "Not saved: that is not a valid phone number. Ask the caller for the number "
                    "to call them back on, with the area code, then try again."
                )
        else:
            callback_number = state.caller_number
        if not callback_number:
            return "Ask the caller for a phone number to call them back on, then try again."
        try:
            await self._api.take_message(
                name=name,
                phone=callback_number,
                note=note,
                call_id=state.call_id,
                patient_id=state.patient.id if state.patient else None,
            )
        except ToolsApiUnavailable:
            return (
                "The message could not be saved. Apologise and ask the caller to call back later."
            )
        state.message_taken = True
        return "Message saved. Tell the caller a member of staff will call them back."
