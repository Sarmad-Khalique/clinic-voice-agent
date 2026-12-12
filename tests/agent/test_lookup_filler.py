"""The code guarantee behind "let me check": a silent lookup gets a spoken filler.

Feeds hand-built LLM chunks through the stream filter, so no LLM or audio is involved.
"""

from collections.abc import AsyncIterator

from livekit.agents import FlushSentinel, llm

from clinic_agent.agent import LOOKUP_TOOLS, Receptionist, speak_before_silent_lookups


def text(content: str) -> llm.ChatChunk:
    return llm.ChatChunk(id="c", delta=llm.ChoiceDelta(role="assistant", content=content))


def tool_call(name: str) -> llm.ChatChunk:
    call = llm.FunctionToolCall(name=name, arguments="{}", call_id=f"call-{name}")
    return llm.ChatChunk(id="c", delta=llm.ChoiceDelta(role="assistant", tool_calls=[call]))


async def stream(*chunks: llm.ChatChunk | str) -> AsyncIterator[llm.ChatChunk | str]:
    for chunk in chunks:
        yield chunk


async def run(*chunks: llm.ChatChunk | str) -> list:
    filtered = speak_before_silent_lookups(
        stream(*chunks), lookup_tools=LOOKUP_TOOLS, filler=lambda: "Let me check that for you."
    )
    return [chunk async for chunk in filtered]


async def test_silent_lookup_gets_a_filler_flushed_to_speech_right_away():
    call = tool_call("list_available_slots")

    out = await run(call)

    assert out[0] is call  # the tool call itself passes through untouched
    assert out[1] == "Let me check that for you. "
    assert isinstance(out[2], FlushSentinel)
    assert len(out) == 3


async def test_no_filler_when_the_model_already_said_something():
    out = await run(text("Sure, one moment."), tool_call("find_patient"))

    assert not any(isinstance(chunk, FlushSentinel) for chunk in out)
    assert len(out) == 2


async def test_plain_string_chunks_count_as_speech():
    out = await run("Okay, let me look.", tool_call("find_patient"))

    assert len(out) == 2


async def test_whitespace_alone_is_not_speech():
    out = await run(text("  "), tool_call("find_patient"))

    assert isinstance(out[-1], FlushSentinel)


async def test_no_filler_for_tools_that_are_not_lookups():
    # end_call, and the booking read-back, should not start with "let me check".
    out = await run(tool_call("end_call"))

    assert len(out) == 1


async def test_ordinary_replies_pass_through_unchanged():
    chunks = (text("We're open "), text("until 5 PM."))

    out = await run(*chunks)

    assert out == list(chunks)


def test_lookup_tool_names_match_real_tools():
    # A renamed tool would silently lose its filler; this catches it.
    assert LOOKUP_TOOLS <= set(dir(Receptionist))
