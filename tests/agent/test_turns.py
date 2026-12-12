"""Per-turn latency capture and the in-order logging queue: plain Python, no LiveKit."""

import asyncio

import pytest

from clinic_agent.clients.tools_api import ToolsApiUnavailable
from clinic_agent.turns import TurnLogger, TurnRecord, turn_from_message

# --- turning a conversation message into a record -----------------------------------


def test_agent_turn_latencies_become_whole_milliseconds():
    turn = turn_from_message(
        "assistant",
        "We're open until 5 PM.",
        {"e2e_latency": 1.2346, "llm_node_ttft": 0.4006, "tts_node_ttfb": 0.25},
    )

    assert turn == TurnRecord(
        role="assistant",
        text="We're open until 5 PM.",
        e2e_latency_ms=1235,
        llm_ttft_ms=401,
        tts_ttfb_ms=250,
    )


def test_missing_metrics_stay_empty():
    # A reply after a tool call isn't tied to the caller stopping, so it has no e2e latency.
    turn = turn_from_message("assistant", "I found two times.", {"llm_node_ttft": 0.3})

    assert (turn.e2e_latency_ms, turn.llm_ttft_ms, turn.tts_ttfb_ms) == (None, 300, None)


def test_caller_turns_carry_text_only():
    turn = turn_from_message("user", "Hi there", {"transcription_delay": 0.2})

    assert turn == TurnRecord(role="user", text="Hi there")


@pytest.mark.parametrize(
    ("role", "text"), [("system", "You are..."), ("developer", "x"), ("assistant", "  ")]
)
def test_instructions_and_empty_messages_are_skipped(role, text):
    assert turn_from_message(role, text, {}) is None


def test_negative_latency_is_dropped_not_stored():
    # The API rejects negative values; a clock glitch shouldn't lose the whole turn.
    turn = turn_from_message("assistant", "Okay.", {"e2e_latency": -0.01})

    assert turn.e2e_latency_ms is None


# --- the logging queue -----------------------------------------------------------------


class FakeApi:
    def __init__(self, *, fail_on: str | None = None, delay: float = 0) -> None:
        self.logged: list[tuple[int, str]] = []
        self._fail_on = fail_on
        self._delay = delay

    async def log_turn(self, *, call_id: int, role: str, text: str, **latencies) -> None:
        await asyncio.sleep(self._delay)
        if text == self._fail_on:
            raise ToolsApiUnavailable("api down")
        self.logged.append((call_id, text))


def turn(text: str) -> TurnRecord:
    return TurnRecord(role="user", text=text)


async def test_turns_are_logged_in_order_even_when_requests_are_slow():
    api = FakeApi(delay=0.01)
    logger = TurnLogger(api, call_id=7)

    for text in ["one", "two", "three"]:
        logger.record(turn(text))
    await logger.aclose()

    assert api.logged == [(7, "one"), (7, "two"), (7, "three")]


async def test_record_returns_immediately_without_waiting_for_the_api():
    api = FakeApi(delay=1)
    logger = TurnLogger(api, call_id=7)

    logger.record(turn("one"))  # must not block the voice loop

    assert api.logged == []
    await logger.aclose(timeout=0.01)


async def test_a_failed_turn_does_not_stop_later_ones():
    api = FakeApi(fail_on="two")
    logger = TurnLogger(api, call_id=7)

    for text in ["one", "two", "three"]:
        logger.record(turn(text))
    await logger.aclose()

    assert api.logged == [(7, "one"), (7, "three")]


async def test_close_gives_up_after_the_timeout():
    api = FakeApi(delay=10)
    logger = TurnLogger(api, call_id=7)
    logger.record(turn("slow"))

    await asyncio.wait_for(logger.aclose(timeout=0.05), timeout=1)

    assert api.logged == []


async def test_turns_after_close_are_ignored():
    api = FakeApi()
    logger = TurnLogger(api, call_id=7)
    await logger.aclose()

    logger.record(turn("late"))
    await asyncio.sleep(0)

    assert api.logged == []
