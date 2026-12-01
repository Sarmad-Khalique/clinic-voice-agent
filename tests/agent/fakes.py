"""An in-memory stand-in for the tools API, satisfying the agent's ToolsApi protocol."""

from dataclasses import dataclass, field
from datetime import date, datetime, time

from clinic_agent.clients.tools_api import (
    Appointment,
    Patient,
    Provider,
    Slot,
    SlotUnavailable,
    ToolsApiUnavailable,
)


@dataclass
class FakeToolsApi:
    providers: list[Provider] = field(default_factory=list)
    patients: list[Patient] = field(default_factory=list)
    slots: list[Slot] = field(default_factory=list)
    taken_slot_ids: set[int] = field(default_factory=set)
    down: bool = False

    calls: list[tuple[str, dict]] = field(default_factory=list)
    messages: list[dict] = field(default_factory=list)

    def _record(self, operation: str, /, **kwargs) -> None:
        self.calls.append((operation, kwargs))
        if self.down:
            raise ToolsApiUnavailable(operation)

    def calls_to(self, operation: str) -> list[dict]:
        return [kwargs for called, kwargs in self.calls if called == operation]

    async def list_providers(self) -> list[Provider]:
        self._record("list_providers")
        return self.providers

    async def find_patient(self, *, name: str, dob: date) -> Patient | None:
        self._record("find_patient", name=name, dob=dob)
        return next(
            (p for p in self.patients if p.dob == dob and p.name.lower() == name.lower()), None
        )

    async def available_slots(
        self,
        *,
        start_date: date,
        end_date: date,
        provider_id: int | None = None,
        earliest: time | None = None,
        latest: time | None = None,
    ) -> list[Slot]:
        self._record(
            "available_slots",
            start_date=start_date,
            end_date=end_date,
            provider_id=provider_id,
            earliest=earliest,
            latest=latest,
        )
        return [s for s in self.slots if s.id not in self.taken_slot_ids][:3]

    async def book(self, *, patient_id: int, slot_id: int, idempotency_key: str) -> Appointment:
        self._record(
            "book", patient_id=patient_id, slot_id=slot_id, idempotency_key=idempotency_key
        )
        if slot_id in self.taken_slot_ids:
            raise SlotUnavailable()
        slot = next(s for s in self.slots if s.id == slot_id)
        self.taken_slot_ids.add(slot_id)
        return Appointment(
            **slot.model_dump(exclude={"id"}),
            id=100 + slot_id,
            slot_id=slot_id,
            patient_id=patient_id,
            status="booked",
        )

    async def take_message(
        self,
        *,
        name: str,
        phone: str,
        note: str,
        call_id: int | None = None,
        patient_id: int | None = None,
    ) -> int:
        self._record("take_message", name=name, phone=phone, note=note)
        self.messages.append(
            {
                "name": name,
                "phone": phone,
                "note": note,
                "call_id": call_id,
                "patient_id": patient_id,
            }
        )
        return len(self.messages)


def slot(slot_id: int, start: datetime, provider: str = "Dr. James Carter") -> Slot:
    return Slot(id=slot_id, provider_id=1, provider_name=provider, start_local=start)
