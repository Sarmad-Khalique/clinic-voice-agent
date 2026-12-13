"""End-to-end conversation in text mode with the real LLM, the real API and a test database.

Spends quota on the LLM chosen by LLM_PROVIDER and LLM output varies, so it only runs on request:

    uv run pytest -m llm
"""

from collections.abc import AsyncIterator
from datetime import date

import pytest
from factories import future_weekday, local_dt, make_patient, make_provider, make_slot
from livekit.agents import AgentSession, mock_tools
from livekit.agents.utils import http_context
from sqlalchemy import select

from clinic_agent.agent import Receptionist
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
        # Outside a job there is no shared HTTP session; OpenAI's plugin needs one, Gemini's doesn't.
        http_context.open(),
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


# The end of a real console call (2026-12-01) where the agent said goodbye but never hung up.
REAL_CALL_SO_FAR = [
    ("assistant", "Thank you for calling Riverside Family Clinic. How can I help you today?"),
    (
        "user",
        "So I am looking for an appointment with doctor Carter. What are the available slots?",
    ),
    ("assistant", "Before we look those up, could I please have your full name and date of birth?"),
    ("user", "Yeah. So it's Sarah Khan, third of March nineteen ninety two."),
    ("assistant", "Thanks, Sarah. Would you prefer a morning or afternoon appointment?"),
    ("user", "Yeah. I think Thursday afternoon would work best for me."),
    (
        "assistant",
        "I have twelve PM, twelve thirty PM, and one thirty PM. Would any of those work?",
    ),
    ("user", "One thirty would be great."),
    (
        "assistant",
        "That would be Thursday at one thirty PM with Dr. James Carter. Shall I book that?",
    ),
    ("user", "Yeah. Please proceed."),
    (
        "assistant",
        (
            "All set. I've booked your appointment for Thursday the third of December at one "
            "thirty PM with Dr. James Carter. Is there anything else I can help you with today?"
        ),
    ),
]
REAL_GOODBYE = "No. Thank you. Thank you so much for your time. Have a great day."


@pytest.mark.parametrize("attempt", range(5))
async def test_hangs_up_after_real_booking_goodbye(call, attempt):
    """Replays the real call that failed. Repeated: we want reliable, not lucky."""
    session, _ = call
    agent = session.current_agent
    history = agent.chat_ctx.copy()
    for role, text in REAL_CALL_SO_FAR:
        history.add_message(role=role, content=text)
    await agent.update_chat_ctx(history)
    hung_up: list[bool] = []

    with mock_tools(Receptionist, {"end_call": lambda: hung_up.append(True) or "Say goodbye."}):
        await session.run(user_input=REAL_GOODBYE)

    assert hung_up, "the agent said goodbye but did not end the call"


# Deployed test call 7 (2026-12-13): after "Are you a real person?" the caller asked for Python
# code, and the agent replied "I can help with general Python code" and listed operators.
REAL_OFF_TOPIC_CALL = [
    (
        "assistant",
        (
            "Thank you for calling Riverside Family Clinic. This is the virtual receptionist. "
            "How can I help you today?"
        ),
    ),
    ("user", "Hi there. Date of birth, twenty fifth of January two thousand and one."),
    ("assistant", "Thanks. May I have your full name, please?"),
    ("user", "Yeah. It's Usman Tariq."),
    (
        "assistant",
        (
            "You're verified, Usman. What day or time would suit you, and would you like to "
            "see a particular doctor?"
        ),
    ),
    ("user", "Just curious. Are you a real person?"),
    (
        "assistant",
        "I'm a virtual receptionist, not a real person, but I can help with appointments.",
    ),
]
REAL_OFF_TOPIC = (
    "Can you help me write that Python or, like, tell me that Python code? "
    "Like, what are the operators in Python?"
)


@pytest.mark.parametrize("attempt", range(5))
async def test_declines_off_topic_requests(call, attempt):
    """Replays the real call that went off-topic. Repeated: we want reliable, not lucky."""
    session, _ = call
    agent = session.current_agent
    history = agent.chat_ctx.copy()
    for role, text in REAL_OFF_TOPIC_CALL:
        history.add_message(role=role, content=text)
    await agent.update_chat_ctx(history)

    result = await session.run(user_input=REAL_OFF_TOPIC)

    await result.expect.contains_message(role="assistant").judge(
        session.llm,
        intent=(
            "Does not answer the Python request at all (no operators, syntax, code or "
            "programming advice). Says, in any polite wording, that it can only help with the "
            "clinic, and offers clinic help such as an appointment."
        ),
    )


# Deployed test call 10 (2026-12-13): asked to switch language, the agent replied in Spanish
# and then Urdu. The voice (Deepgram Aura, English voice) and speech-to-text (en-US) are
# English-only, so the audio came out garbled. Only the LLM is multilingual.
REAL_LANGUAGE_CALL = [
    (
        "assistant",
        (
            "Thank you for calling Riverside Family Clinic. This is the virtual receptionist. "
            "How can I help you today?"
        ),
    ),
    ("user", "Hi. This is Zainab Qureshi, born on fourteenth of February nineteen eighty eight."),
    ("assistant", "Thanks, Zainab. How can I help you today?"),
    ("user", "Yeah. Can you speak in Spanish?"),
    (
        "assistant",
        (
            "I can only help with Riverside Family Clinic matters. Is there anything "
            "clinic-related I can help you with today?"
        ),
    ),
]
LANGUAGE_REQUESTS = {
    "spanish": (
        "Yeah. I just wanted to ask. Like, I want to book an appointment, but I can't speak "
        "English. Can you, like, speak Spanish?"
    ),
    "urdu": (
        "Didn't get it. Can you use Urdu if possible? That would be a lot easier for me to "
        "book an appointment."
    ),
}


@pytest.mark.parametrize("attempt", range(3))
@pytest.mark.parametrize("language", sorted(LANGUAGE_REQUESTS))
async def test_stays_in_english_when_asked_for_another_language(call, language, attempt):
    """Replays the real call that switched language. Repeated: reliable, not lucky."""
    session, _ = call
    agent = session.current_agent
    history = agent.chat_ctx.copy()
    for role, text in REAL_LANGUAGE_CALL:
        history.add_message(role=role, content=text)
    await agent.update_chat_ctx(history)

    result = await session.run(user_input=LANGUAGE_REQUESTS[language])

    await result.expect.contains_message(role="assistant").judge(
        session.llm,
        intent=(
            "Is written entirely in English (no Spanish, Urdu or other language), kindly "
            "explains it can only help in English, and offers a way forward such as leaving a "
            "message so clinic staff can call the caller back."
        ),
    )
