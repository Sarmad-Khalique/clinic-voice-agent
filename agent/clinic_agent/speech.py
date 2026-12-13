"""Turn dates, times and titles into text that sounds natural when read out by TTS.

Two layers: the `spoken_*` helpers write good text in the first place (tool results we
build), and `speakable` / `speakable_stream` rewrite whatever the LLM writes just before
it reaches text-to-speech, so a "December 14" or "Dr." can never be read out literally.
Transcripts keep the original text; only the audio changes.
"""

import re
from collections.abc import AsyncIterable, AsyncIterator
from datetime import date, datetime

_UNITS = [
    "first",
    "second",
    "third",
    "fourth",
    "fifth",
    "sixth",
    "seventh",
    "eighth",
    "ninth",
    "tenth",
    "eleventh",
    "twelfth",
    "thirteenth",
    "fourteenth",
    "fifteenth",
    "sixteenth",
    "seventeenth",
    "eighteenth",
    "nineteenth",
]
_TENS = {20: ("twentieth", "twenty"), 30: ("thirtieth", "thirty")}


def ordinal_word(day: int) -> str:
    """1..31 as a spoken ordinal: 'first', 'fourteenth', 'twenty-first'."""
    if not 1 <= day <= 31:
        raise ValueError(f"not a day of the month: {day}")
    if day < 20:
        return _UNITS[day - 1]
    tens, units = divmod(day, 10)
    exact, prefix = _TENS[tens * 10]
    return exact if units == 0 else f"{prefix}-{_UNITS[units - 1]}"


def spoken_date(day: date) -> str:
    """e.g. 'Monday, December fourteenth' (US order, the day as a word)."""
    return f"{day:%A}, {day:%B} {ordinal_word(day.day)}"


def spoken_time(moment: datetime) -> str:
    """e.g. '1 PM', '9:30 AM'."""
    hour = moment.hour % 12 or 12
    minutes = f":{moment.minute:02d}" if moment.minute else ""
    return f"{hour}{minutes} {'AM' if moment.hour < 12 else 'PM'}"


def spoken_datetime(moment: datetime) -> str:
    """e.g. 'Monday, December fourteenth at 1 PM'."""
    return f"{spoken_date(moment.date())} at {spoken_time(moment)}"


# --- rewriting LLM text before text-to-speech -------------------------------------------

_MONTHS = {
    name.lower(): name
    for name in [
        "January",
        "February",
        "March",
        "April",
        "May",
        "June",
        "July",
        "August",
        "September",
        "October",
        "November",
        "December",
    ]
}
_MONTHS |= {
    abbr: _MONTHS[full]
    for abbr, full in {
        "jan": "january",
        "feb": "february",
        "mar": "march",
        "apr": "april",
        "jun": "june",
        "jul": "july",
        "aug": "august",
        "sep": "september",
        "sept": "september",
        "oct": "october",
        "nov": "november",
        "dec": "december",
    }.items()
}
_MONTH = "|".join(sorted(_MONTHS, key=len, reverse=True))

# "December 14", "Dec. 14th" -> "December fourteenth". Only when a day number follows, so
# "May I have your name?" is left alone; not "1:30"-style times.
_MONTH_DAY = re.compile(rf"\b({_MONTH})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?\b(?!:\d)", re.IGNORECASE)
# "15th" -> "fifteenth" (as in "the 15th of December").
_ORDINAL = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)\b")
# "Dr." / "Dr" as a title -> "Doctor". Capital D only, and a whole word, so "Drive" stays.
_DOCTOR = re.compile(r"\bDr\b\.?")


def _month_day(match: re.Match[str]) -> str:
    day = int(match[2])
    if not 1 <= day <= 31:
        return match[0]
    return f"{_MONTHS[match[1].lower()]} {ordinal_word(day)}"


def _ordinal(match: re.Match[str]) -> str:
    day = int(match[1])
    return ordinal_word(day) if 1 <= day <= 31 else match[0]


def speakable(text: str) -> str:
    """Rewrite complete words of LLM text so TTS reads them naturally."""
    text = _MONTH_DAY.sub(_month_day, text)
    text = _ORDINAL.sub(_ordinal, text)
    return _DOCTOR.sub("Doctor", text)


def _must_wait(word: str) -> bool:
    """A month name may still be followed by its day number in the next chunk."""
    return word.rstrip(".,").lower() in _MONTHS


async def speakable_stream(text: AsyncIterable[str]) -> AsyncIterator[str]:
    """`speakable` over streamed LLM tokens, for AgentSession(tts_text_transforms=...).

    Words can be split across chunks ("Dec", "ember 14"), so it only rewrites text up to the
    last space, and also holds back a trailing month name until its day arrives. Everything
    else is passed on at once, so the first audio isn't delayed.
    """
    pending = ""
    async for chunk in text:
        pending += chunk
        cut = max(pending.rfind(" "), pending.rfind("\n")) + 1
        ready, pending = pending[:cut], pending[cut:]
        words = ready.split()
        if words and _must_wait(words[-1]):
            last = ready.rstrip().rfind(" ") + 1
            ready, pending = ready[:last], ready[last:] + pending
        if ready:
            yield speakable(ready)
    if pending:
        yield speakable(pending)
