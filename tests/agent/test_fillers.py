"""Filler phrases and the slow-work reminder: plain Python, no LiveKit."""

import asyncio

import pytest

from clinic_agent.fillers import PhraseRotation, run_with_reminder


def test_rotation_never_repeats_a_phrase_back_to_back():
    rotation = PhraseRotation(["a", "b", "c"])

    picked = [rotation.next() for _ in range(6)]

    assert picked == ["a", "b", "c", "a", "b", "c"]


def test_rotation_needs_at_least_one_phrase():
    with pytest.raises(ValueError):
        PhraseRotation([])


async def test_no_reminder_when_work_finishes_in_time():
    reminders: list[str] = []

    result = await run_with_reminder(
        asyncio.sleep(0, result="done"), after=0.05, remind=lambda: reminders.append("still")
    )
    await asyncio.sleep(0.1)  # past the deadline: a timer left running would fire now

    assert result == "done"
    assert reminders == []


async def test_reminds_once_when_work_is_slow():
    reminders: list[str] = []

    result = await run_with_reminder(
        asyncio.sleep(0.15, result="done"), after=0.05, remind=lambda: reminders.append("still")
    )

    assert result == "done"
    assert reminders == ["still"]


async def test_no_reminder_after_work_fails():
    reminders: list[str] = []

    async def fails() -> None:
        raise RuntimeError("api down")

    with pytest.raises(RuntimeError):
        await run_with_reminder(fails(), after=0.05, remind=lambda: reminders.append("still"))
    await asyncio.sleep(0.1)

    assert reminders == []
