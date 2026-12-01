"""End-to-end conversation in text mode with the real LLM, the real API and a test database.

Spends Gemini quota and LLM output varies, so it only runs on request:

    uv run pytest -m llm
"""

from collections.abc import AsyncIterator
from datetime import date

import pytest
from factories import future_weekday, local_dt, make_patient, make_provider, make_slot
from livekit.agents import AgentSession
from sqlalchemy import select

from clinic_agent.config import get_settings
from clinic_agent.main import build_llm, build_receptionist
from clinic_agent.speech import spoken_date
from clinic_agent.state import CallState
from clinic_api.models import Appointment

pytestmark = pytest.mark.llm


@pytest.fixture
def clinic(db):
    carter = make_provider(db, name="Dr. James Carter")
    make_patient(db, name="Sarah Khan", dob=date(1992, 3, 3))
    day = future_weekday()
    slots = {
        hhmm: make_slot(db, carter, local_dt(day, hhmm)) for hhmm in ["13:00", "13:30", "14:00"]
    }
    return day, slots


@pytest.fixture
async def call(tools_api, clinic) -> AsyncIterator[tuple[AgentSession, CallState]]:
    settings = get_settings()
    state = CallState(caller_number="+923009998888")
    receptionist = await build_receptionist(tools_api, state, settings)
    async with (
        build_llm(settings) as llm,
        AgentSession[CallState](llm=llm, userdata=state) as session,
    ):
        await session.start(receptionist)
        yield session, state


async def test_books_after_verification_and_confirmation(call, clinic, db):
    session, state = call
    day, slots = clinic

    await session.run(user_input="Hi, I'd like to book an appointment please.")

    verify = await session.run(user_input="Sarah Khan, born on the 3rd of March 1992.")
    verify.expect.contains_function_call(name="find_patient")
    assert state.patient is not None

    search = await session.run(
        user_input=f"Something in the afternoon on {spoken_date(day)} with Dr. Carter."
    )
    search.expect.contains_function_call(name="list_available_slots")
    assert slots["13:00"].id in state.offered_slots

    await session.run(user_input="The 1 PM one, please.")
    assert state.booked == [], "booked before the caller confirmed the read-back"

    confirm = await session.run(user_input="Yes, please book it.")
    confirm.expect.contains_function_call(name="book_appointment")

    assert state.outcome == "booked"
    booked = db.scalars(select(Appointment)).one()
    assert booked.slot_id == slots["13:00"].id
