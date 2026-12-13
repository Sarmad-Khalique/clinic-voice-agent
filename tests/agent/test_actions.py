"""The logic behind each LLM tool, with an in-memory API (no LiveKit, no network)."""

from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest
from fakes import FakeToolsApi, slot

from clinic_agent.clients.tools_api import Patient
from clinic_agent.state import CallState
from clinic_agent.tools.actions import ReceptionistActions

TZ = ZoneInfo("America/New_York")
SARAH = Patient(id=1, name="Sarah Khan", dob=date(1992, 3, 3), phone="+923001000000")
WED_1PM = datetime(2026, 12, 2, 13, 0, tzinfo=TZ)
WED_130PM = datetime(2026, 12, 2, 13, 30, tzinfo=TZ)


@pytest.fixture
def api() -> FakeToolsApi:
    return FakeToolsApi(patients=[SARAH], slots=[slot(50, WED_1PM), slot(52, WED_130PM)])


@pytest.fixture
def state() -> CallState:
    return CallState(caller_number="+923009998888")


@pytest.fixture
def actions(api, state) -> ReceptionistActions:
    return ReceptionistActions(api, state, max_identification_attempts=2)


async def identified(actions: ReceptionistActions) -> None:
    await actions.identify(full_name="Sarah Khan", date_of_birth="1992-03-03")


# --- identification -------------------------------------------------------------------


async def test_identify_match_remembers_patient(actions, state):
    reply = await actions.identify(full_name="Sarah Khan", date_of_birth="1992-03-03")

    assert state.patient == SARAH
    assert "Sarah Khan" in reply


async def test_first_miss_asks_to_try_again(actions, state):
    reply = await actions.identify(full_name="Nobody", date_of_birth="1992-03-03")

    assert state.patient is None
    assert state.failed_identifications == 1
    assert "attempt 1 of 2" in reply


async def test_second_miss_says_offer_a_message(actions, state):
    await actions.identify(full_name="Nobody", date_of_birth="1992-03-03")

    reply = await actions.identify(full_name="Nobody", date_of_birth="1992-03-03")

    assert state.failed_identifications == 2
    assert "message" in reply


async def test_no_lookup_after_attempts_are_used_up(actions, api):
    for _ in range(2):
        await actions.identify(full_name="Nobody", date_of_birth="1992-03-03")

    reply = await actions.identify(full_name="Sarah Khan", date_of_birth="1992-03-03")

    assert len(api.calls_to("find_patient")) == 2
    assert "message" in reply


async def test_invalid_date_does_not_use_an_attempt(actions, api, state):
    reply = await actions.identify(full_name="Sarah Khan", date_of_birth="1992-02-31")

    assert api.calls_to("find_patient") == []
    assert state.failed_identifications == 0
    assert "date" in reply.lower()


async def test_api_down_during_identify_does_not_use_an_attempt(actions, api, state):
    api.down = True

    reply = await actions.identify(full_name="Sarah Khan", date_of_birth="1992-03-03")

    assert state.failed_identifications == 0
    assert "not responding" in reply


# --- finding slots -------------------------------------------------------------------


async def test_find_slots_lists_and_remembers_offers(actions, state):
    reply = await actions.find_slots(start_date="2026-12-02", earliest_time="12:00")

    assert set(state.offered_slots) == {50, 52}
    assert "Slot 50: Wednesday, December second at 1 PM with Dr. James Carter" in reply
    assert "Slot 52: Wednesday, December second at 1:30 PM with Dr. James Carter" in reply


async def test_find_slots_passes_filters_to_api(actions, api):
    await actions.find_slots(
        start_date="2026-12-02",
        end_date="2026-12-04",
        doctor_id=2,
        earliest_time="12:00",
        latest_time="17:00",
    )

    [call] = api.calls_to("available_slots")
    assert call["start_date"] == date(2026, 12, 2)
    assert call["end_date"] == date(2026, 12, 4)
    assert call["provider_id"] == 2
    assert (call["earliest"].hour, call["latest"].hour) == (12, 17)


async def test_find_slots_single_day_when_no_end_date(actions, api):
    await actions.find_slots(start_date="2026-12-02")

    [call] = api.calls_to("available_slots")
    assert call["end_date"] == date(2026, 12, 2)


async def test_find_slots_none_free(actions, api):
    api.slots = []

    reply = await actions.find_slots(start_date="2026-12-02")

    assert "No free slots" in reply


async def test_find_slots_invalid_time(actions, api):
    reply = await actions.find_slots(start_date="2026-12-02", earliest_time="lunchtime")

    assert api.calls_to("available_slots") == []
    assert "time" in reply.lower()


# --- booking -------------------------------------------------------------------------
# Booking is two-step and enforced in code: the first book() call for a slot only reads it
# back; a second call for the same slot books it, and only after the caller has spoken again.


async def ready_to_book(actions: ReceptionistActions) -> None:
    await identified(actions)
    await actions.find_slots(start_date="2026-12-02")


async def confirm_and_book(actions: ReceptionistActions, slot_id: int) -> str:
    """Read back on caller turn 1, book on caller turn 2 (after the caller said yes)."""
    await actions.book(slot_id=slot_id, caller_turn=1)
    return await actions.book(slot_id=slot_id, caller_turn=2)


async def test_book_requires_identified_caller(actions, api):
    await actions.find_slots(start_date="2026-12-02")

    reply = await confirm_and_book(actions, 50)

    assert api.calls_to("book") == []
    assert "verify" in reply.lower()


async def test_book_requires_slot_offered_in_this_call(actions, api):
    await identified(actions)

    reply = await confirm_and_book(actions, 50)

    assert api.calls_to("book") == []
    assert "not offered" in reply


async def test_first_book_call_reads_back_without_booking(actions, api, state):
    await ready_to_book(actions)

    reply = await actions.book(slot_id=50, caller_turn=1)

    assert api.calls_to("book") == []
    assert state.booked == []
    assert "Wednesday, December second at 1 PM with Dr. James Carter" in reply
    assert "confirm" in reply.lower()


async def test_second_call_in_the_same_caller_turn_does_not_book(actions, api):
    await ready_to_book(actions)
    await actions.book(slot_id=50, caller_turn=1)

    reply = await actions.book(slot_id=50, caller_turn=1)

    assert api.calls_to("book") == []
    assert "wait" in reply.lower()


async def test_switching_slot_restarts_confirmation(actions, api):
    await ready_to_book(actions)
    await actions.book(slot_id=50, caller_turn=1)

    reply = await actions.book(slot_id=52, caller_turn=2)

    assert api.calls_to("book") == []
    assert "1:30 PM" in reply


async def test_book_after_confirmation_uses_identified_patient_and_key(actions, api, state):
    await ready_to_book(actions)

    reply = await confirm_and_book(actions, 50)

    [call] = api.calls_to("book")
    assert call["patient_id"] == SARAH.id
    assert call["idempotency_key"] == f"{state.session_id}:book:50"
    assert state.outcome == "booked"
    assert "Booked" in reply and "Wednesday, December second at 1 PM" in reply


async def test_book_taken_slot_is_withdrawn_from_offers(actions, api, state):
    await ready_to_book(actions)
    api.taken_slot_ids.add(50)

    reply = await confirm_and_book(actions, 50)

    assert 50 not in state.offered_slots
    assert "just taken" in reply
    assert state.outcome == "no_action"


async def test_book_when_api_down(actions, api, state):
    await ready_to_book(actions)
    api.down = True

    reply = await confirm_and_book(actions, 50)

    assert "not responding" in reply
    assert state.booked == []


async def test_confirmation_survives_an_outage(actions, api, state):
    """Caller already said yes; the API was down. 'Try again' shouldn't need another yes."""
    await ready_to_book(actions)
    await actions.book(slot_id=50, caller_turn=1)
    api.down = True
    await actions.book(slot_id=50, caller_turn=2)
    api.down = False

    reply = await actions.book(slot_id=50, caller_turn=3)

    assert "Booked" in reply
    assert state.outcome == "booked"


# --- messages and outcome ------------------------------------------------------------


async def test_message_defaults_to_caller_number(actions, api, state):
    reply = await actions.take_message(name="Unknown caller", note="Please call back")

    assert api.messages[0]["phone"] == "+923009998888"
    assert state.outcome == "message_taken"
    assert "saved" in reply


async def test_message_links_identified_patient(actions, api, state):
    await identified(actions)

    await actions.take_message(name="Sarah Khan", note="Lab results", phone="+923001112222")

    assert api.messages[0]["patient_id"] == SARAH.id
    assert api.messages[0]["phone"] == "+923001112222"


async def test_message_without_any_phone_asks_for_one(actions, api, state):
    state.caller_number = None

    reply = await actions.take_message(name="Unknown caller", note="Please call back")

    assert api.messages == []
    assert "phone" in reply.lower()


async def test_message_rejects_a_date_given_as_phone(actions, api, state):
    """Real call: with no caller ID, the LLM put the date of birth in the phone field."""
    state.caller_number = None

    reply = await actions.take_message(name="Usman Tariq", note="Call back", phone="2001-01-25")

    assert api.messages == []
    assert not state.message_taken
    assert "phone" in reply.lower()


async def test_message_phone_is_normalised(actions, api):
    await actions.take_message(name="Sarah Khan", note="Call back", phone="0300-111 2222")

    assert api.messages[0]["phone"] == "03001112222"


def test_new_call_outcome_is_no_action():
    assert CallState().outcome == "no_action"
