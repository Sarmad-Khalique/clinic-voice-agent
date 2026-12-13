"""The agent's HTTP client, tested against the real tools API running in-process."""

from datetime import date

import httpx
import pytest
from factories import TZ, future_weekday, local_dt, make_patient, make_provider, make_slot
from sqlalchemy import select

from clinic_agent.clients.tools_api import SlotUnavailable, ToolsApiClient, ToolsApiUnavailable
from clinic_agent.config import AgentSettings
from clinic_api.models import CallTurn


@pytest.fixture
def clinic(db):
    provider = make_provider(db, name="Dr. James Carter")
    patient = make_patient(db, name="Sarah Khan", dob=date(1992, 3, 3))
    slot = make_slot(db, provider, local_dt(future_weekday(), "13:00"))
    return provider, patient, slot


# --- happy paths against the real API ----------------------------------------------


async def test_list_providers(tools_api, clinic):
    provider, _, _ = clinic

    [found] = await tools_api.list_providers()

    assert (found.id, found.name) == (provider.id, "Dr. James Carter")


async def test_find_patient_tolerates_misspelling(tools_api, clinic):
    _, patient, _ = clinic

    found = await tools_api.find_patient(name="sara khan", dob=date(1992, 3, 3))

    assert found is not None
    assert found.id == patient.id


async def test_find_patient_returns_none_when_no_match(tools_api, clinic):
    assert await tools_api.find_patient(name="Sarah Khan", dob=date(1992, 3, 4)) is None


async def test_available_slots_have_local_start_time(tools_api, clinic):
    provider, _, slot = clinic
    day = future_weekday()

    [found] = await tools_api.available_slots(start_date=day, end_date=day, provider_id=provider.id)

    assert found.id == slot.id
    assert found.provider_name == "Dr. James Carter"
    assert found.start_local == local_dt(day, "13:00")
    assert found.start_local.utcoffset() == TZ.utcoffset(found.start_local)


async def test_book_returns_appointment(tools_api, clinic):
    _, patient, slot = clinic

    appointment = await tools_api.book(patient_id=patient.id, slot_id=slot.id, idempotency_key="k1")

    assert (appointment.patient_id, appointment.slot_id) == (patient.id, slot.id)


async def test_book_retry_with_same_key_returns_same_appointment(tools_api, clinic):
    _, patient, slot = clinic
    first = await tools_api.book(patient_id=patient.id, slot_id=slot.id, idempotency_key="k1")

    again = await tools_api.book(patient_id=patient.id, slot_id=slot.id, idempotency_key="k1")

    assert again.id == first.id


async def test_book_taken_slot_raises_slot_unavailable(tools_api, clinic, db):
    _, patient, slot = clinic
    other = make_patient(db, name="Ali Raza")
    await tools_api.book(patient_id=other.id, slot_id=slot.id, idempotency_key="other")

    with pytest.raises(SlotUnavailable):
        await tools_api.book(patient_id=patient.id, slot_id=slot.id, idempotency_key="mine")


async def test_call_lifecycle_and_message(tools_api):
    call_id = await tools_api.start_call(from_number="+923001234567")
    message_id = await tools_api.take_message(
        name="Sarah Khan", phone="+923001234567", note="Call back", call_id=call_id
    )
    await tools_api.end_call(call_id=call_id, outcome="message_taken")

    assert call_id > 0
    assert message_id > 0


# --- network failures (simulated transport) ----------------------------------------


def flaky_client(responses: list[Exception | httpx.Response]) -> tuple[ToolsApiClient, list]:
    """A client whose transport replays `responses` in order and records each request."""
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        outcome = responses[len(seen) - 1]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://api")
    return ToolsApiClient(http, retries=1), seen


async def test_log_turn_stores_latency(tools_api, db):
    call_id = await tools_api.start_call(from_number="+12125550142")

    await tools_api.log_turn(
        call_id=call_id,
        role="assistant",
        text="We're open until 5 PM.",
        e2e_latency_ms=1235,
        llm_ttft_ms=401,
        tts_ttfb_ms=250,
    )

    stored = db.scalars(select(CallTurn)).one()
    assert (stored.call_id, stored.role, stored.e2e_latency_ms) == (call_id, "assistant", 1235)
    assert (stored.llm_ttft_ms, stored.tts_ttfb_ms) == (401, 250)


async def test_read_is_retried_once_after_timeout():
    client, seen = flaky_client([httpx.ReadTimeout("slow"), httpx.Response(200, json=[])])

    assert await client.list_providers() == []
    assert len(seen) == 2


async def test_gives_up_after_one_retry():
    client, seen = flaky_client([httpx.ReadTimeout("slow"), httpx.ConnectError("down")])

    with pytest.raises(ToolsApiUnavailable):
        await client.list_providers()
    assert len(seen) == 2


async def test_server_error_is_retried():
    client, seen = flaky_client([httpx.Response(503), httpx.Response(200, json=[])])

    assert await client.list_providers() == []
    assert len(seen) == 2


async def test_booking_is_retried_because_it_is_idempotent():
    appointment = {
        "id": 7,
        "patient_id": 1,
        "slot_id": 2,
        "status": "booked",
        "provider_id": 1,
        "provider_name": "Dr. James Carter",
        "start_at": "2026-12-02T08:00:00Z",
        "end_at": "2026-12-02T08:30:00Z",
        "start_local": "2026-12-02T13:00:00-05:00",
    }
    client, seen = flaky_client([httpx.ReadTimeout("slow"), httpx.Response(201, json=appointment)])

    booked = await client.book(patient_id=1, slot_id=2, idempotency_key="k1")

    assert booked.id == 7
    assert len(seen) == 2
    assert seen[0].content == seen[1].content  # same key sent both times


async def test_message_is_not_retried_because_it_is_not_idempotent():
    client, seen = flaky_client([httpx.ReadTimeout("slow")])

    with pytest.raises(ToolsApiUnavailable):
        await client.take_message(name="A", phone="1", note="n")
    assert len(seen) == 1


# --- auth ------------------------------------------------------------------------------


def test_client_sends_the_tools_api_key():
    settings = AgentSettings(_env_file=None, tools_api_key="test-tools-key")

    client = ToolsApiClient.from_settings(settings)

    assert client._http.headers["Authorization"] == "Bearer test-tools-key"


def test_client_without_a_key_sends_no_auth_header():
    client = ToolsApiClient.from_settings(AgentSettings(_env_file=None))

    assert "Authorization" not in client._http.headers
