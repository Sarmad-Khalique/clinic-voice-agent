from datetime import date, time

from fastapi import APIRouter

from clinic_api.api.dependencies import ClinicTz, Slots
from clinic_api.api.schemas import SlotOut

router = APIRouter(prefix="/slots", tags=["slots"])


@router.get("/available", response_model=list[SlotOut])
def list_available_slots(
    start_date: date,
    end_date: date,
    slots: Slots,
    tz: ClinicTz,
    provider_id: int | None = None,
    earliest: time | None = None,
    latest: time | None = None,
) -> list[SlotOut]:
    """A few free slots. Dates are inclusive; `earliest`/`latest` are clinic local times."""
    found = slots.find_available(
        start_date=start_date,
        end_date=end_date,
        provider_id=provider_id,
        earliest=earliest,
        latest=latest,
    )
    return [SlotOut.from_entity(slot, tz) for slot in found]
