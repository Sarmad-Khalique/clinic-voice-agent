from collections.abc import AsyncIterator
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from clinic_agent.speech import (
    ordinal_word,
    speakable,
    speakable_stream,
    spoken_date,
    spoken_datetime,
)

TZ = ZoneInfo("America/New_York")


# --- text we write ourselves ------------------------------------------------------------


def test_on_the_hour_omits_minutes():
    assert (
        spoken_datetime(datetime(2026, 12, 2, 13, 0, tzinfo=TZ))
        == "Wednesday, December second at 1 PM"
    )


def test_half_past_keeps_minutes():
    assert (
        spoken_datetime(datetime(2026, 12, 2, 9, 30, tzinfo=TZ))
        == "Wednesday, December second at 9:30 AM"
    )


def test_noon_is_12_pm():
    assert (
        spoken_datetime(datetime(2026, 12, 4, 12, 0, tzinfo=TZ))
        == "Friday, December fourth at 12 PM"
    )


def test_spoken_date_uses_words_not_digits():
    # Deepgram read "December 14" as "December one four" in a test call.
    assert spoken_date(datetime(2026, 12, 14, tzinfo=TZ).date()) == "Monday, December fourteenth"


@pytest.mark.parametrize(
    ("day", "word"),
    [
        (1, "first"),
        (2, "second"),
        (3, "third"),
        (11, "eleventh"),
        (12, "twelfth"),
        (20, "twentieth"),
        (21, "twenty-first"),
        (22, "twenty-second"),
        (30, "thirtieth"),
        (31, "thirty-first"),
    ],
)
def test_ordinal_words(day, word):
    assert ordinal_word(day) == word


# --- text the LLM writes, rewritten just before text-to-speech --------------------------


@pytest.mark.parametrize(
    ("written", "spoken"),
    [
        ("Monday, December 14 at 1 PM", "Monday, December fourteenth at 1 PM"),
        ("on December 14th.", "on December fourteenth."),
        ("Tuesday, Dec 15", "Tuesday, December fifteenth"),
        ("the 15th of December", "the fifteenth of December"),
        ("with Dr. James Carter", "with Doctor James Carter"),
        ("Dr Malik", "Doctor Malik"),
    ],
)
def test_speakable_fixes_dates_and_titles(written, spoken):
    assert speakable(written) == spoken


@pytest.mark.parametrize(
    "unchanged",
    [
        "We're open until 5 PM.",
        "I have 3 times free.",  # a count, not a date
        "Our address is 14 Main Drive.",  # "Drive" is not "Dr."
        "May I have your name?",  # "May" the verb, not the month
        "Call 212 555 0142.",
    ],
)
def test_speakable_leaves_other_text_alone(unchanged):
    assert speakable(unchanged) == unchanged


async def chunks(*parts: str) -> AsyncIterator[str]:
    for part in parts:
        yield part


async def collect(stream: AsyncIterator[str]) -> str:
    return "".join([part async for part in stream])


async def test_stream_fixes_a_date_split_across_chunks():
    # The LLM streams tokens, so "December" and "14" can arrive separately.
    out = await collect(speakable_stream(chunks("That's Monday, Dec", "ember ", "14 at 1", " PM.")))

    assert out == "That's Monday, December fourteenth at 1 PM."


async def test_stream_fixes_a_title_split_across_chunks():
    out = await collect(speakable_stream(chunks("with D", "r.", " James Carter.")))

    assert out == "with Doctor James Carter."


async def test_stream_passes_ordinary_text_through_unchanged():
    out = await collect(speakable_stream(chunks("Sure, ", "let me ", "check that ", "for you.")))

    assert out == "Sure, let me check that for you."


async def test_stream_sends_text_on_without_waiting_for_the_whole_reply():
    # Holding text back would delay the first audio; only the last word may wait.
    stream = speakable_stream(chunks("Let me check ", "that for you."))

    first = await anext(stream)

    assert first == "Let me check "
