from dataclasses import dataclass, field
from uuid import uuid4

from clinic_agent.clients.tools_api import Appointment, Patient, Slot


@dataclass
class CallState:
    """Everything the agent remembers during one phone call.

    The LLM never sets these fields directly: only tool code does, after the API confirms.
    That is what stops a caller from talking the LLM into booking for someone else.
    """

    # Stable id for this conversation; used for idempotency keys, so it exists even if
    # the API was unreachable when the call started (and `call_id` is None).
    session_id: str = field(default_factory=lambda: uuid4().hex)
    call_id: int | None = None
    caller_number: str | None = None

    patient: Patient | None = None
    failed_identifications: int = 0
    offered_slots: dict[int, Slot] = field(default_factory=dict)
    # (slot_id, caller turn it was read back on): booking waits for a later caller turn.
    pending_confirmation: tuple[int, int] | None = None
    booked: list[Appointment] = field(default_factory=list)
    message_taken: bool = False

    def booking_key(self, slot_id: int) -> str:
        """Same call + same slot -> same key, so a retried booking can't double-book."""
        return f"{self.session_id}:book:{slot_id}"

    @property
    def outcome(self) -> str:
        if self.booked:
            return "booked"
        if self.message_taken:
            return "message_taken"
        return "no_action"
