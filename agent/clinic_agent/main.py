"""Entrypoint: wires the voice pipeline and the call record for each call.

uv run python -m clinic_agent.main download-files   # once: VAD + turn-detector weights
uv run python -m clinic_agent.main console          # talk to it locally (Ctrl+T: text mode)
uv run python -m clinic_agent.main dev              # take real phone calls via LiveKit Cloud
"""

import asyncio
import logging
from datetime import datetime

from livekit.agents import (
    AgentServer,
    AgentSession,
    ConversationItemAddedEvent,
    JobContext,
    JobProcess,
    TurnHandlingOptions,
    cli,
    inference,
    llm,
)
from livekit.plugins import deepgram, google, openai, silero

from clinic_agent.agent import Receptionist
from clinic_agent.clients.tools_api import ToolsApiClient, ToolsApiError
from clinic_agent.config import AgentSettings, get_settings
from clinic_agent.prompts.receptionist import (
    SILENCE_CHECK_IN,
    SILENCE_GOODBYE,
    build_instructions,
)
from clinic_agent.silence import SilencePolicy, watch_for_silence
from clinic_agent.speech import speakable_stream
from clinic_agent.state import CallState
from clinic_agent.telephony import CallerInfo, caller_info
from clinic_agent.tools.actions import ReceptionistActions
from clinic_agent.turns import TurnLogger, turn_from_message

logger = logging.getLogger("clinic_agent")


async def build_receptionist(
    api: ToolsApiClient, state: CallState, settings: AgentSettings
) -> Receptionist:
    """Everything one call needs, minus audio. Shared by the entrypoint and the LLM tests."""
    try:
        providers = await api.list_providers()
    except ToolsApiError:
        logger.warning("could not load doctors; continuing without the list")
        providers = []
    instructions = build_instructions(
        clinic_name=settings.clinic_name,
        today=datetime.now(settings.tz).date(),
        timezone=settings.clinic_timezone,
        providers=providers,
    )
    actions = ReceptionistActions(
        api, state, max_identification_attempts=settings.max_identification_attempts
    )
    return Receptionist(
        instructions=instructions,
        actions=actions,
        clinic_name=settings.clinic_name,
        still_working_after=settings.still_working_after_seconds,
    )


def build_llm(settings: AgentSettings) -> llm.LLM:
    """The LLM chosen by LLM_PROVIDER. The rest of the agent only sees the common llm.LLM."""
    model = settings.llm_model_name
    match settings.llm_provider:
        case "google":
            return google.LLM(model=model, api_key=settings.secret("google_api_key"))
        case "openai":
            # Responses API: LiveKit's recommended mode for OpenAI's own platform.
            return openai.responses.LLM(
                model=model,
                api_key=settings.secret("openai_api_key"),
                reasoning={"effort": settings.openai_reasoning_effort},
            )


def log_turns(session: AgentSession, turns: TurnLogger) -> None:
    """Send each finished conversation message, with LiveKit's per-turn latency, to call_turns."""

    @session.on("conversation_item_added")
    def _on_item_added(ev: ConversationItemAddedEvent) -> None:
        item = ev.item
        if isinstance(item, llm.ChatMessage):
            turn = turn_from_message(item.role, item.text_content or "", item.metrics)
            if turn is not None:
                turns.record(turn)


def prewarm(proc: JobProcess) -> None:
    proc.userdata["vad"] = silero.VAD.load()


async def identify_caller(ctx: JobContext, settings: AgentSettings) -> CallerInfo | None:
    """Wait for the caller and read their numbers.

    The caller can be a phone (SIP) participant, a browser user (e.g. LiveKit Meet for free
    testing) or, later, a WhatsApp connector call; LiveKit's default kinds cover all three and
    exclude other agents. Only phone callers carry numbers; for the rest they're None.

    Returns an empty CallerInfo in console mode (no caller in a room), and None if nobody
    joined in time (e.g. they hung up before the agent joined).
    """
    if ctx.is_fake_job():
        return CallerInfo(from_number=None, to_number=None)
    await ctx.connect()
    try:
        participant = await asyncio.wait_for(
            ctx.wait_for_participant(), timeout=settings.caller_join_timeout_seconds
        )
    except TimeoutError:
        return None
    return caller_info(participant.attributes)


_settings = get_settings()
server = AgentServer(
    ws_url=_settings.livekit_url,
    api_key=_settings.optional_secret("livekit_api_key"),
    api_secret=_settings.optional_secret("livekit_api_secret"),
    setup_fnc=prewarm,
)


@server.rtc_session(agent_name=_settings.agent_name)
async def entrypoint(ctx: JobContext) -> None:
    settings = get_settings()
    caller = await identify_caller(ctx, settings)
    if caller is None:
        logger.info("no caller joined; ending job")
        ctx.shutdown(reason="caller left before the agent joined")
        return

    api = ToolsApiClient.from_settings(settings)
    state = CallState(caller_number=caller.from_number)

    try:
        state.call_id = await api.start_call(
            from_number=caller.from_number, to_number=caller.to_number
        )
    except ToolsApiError:
        logger.warning("could not record call start; continuing without a call record")
    turns = TurnLogger(api, call_id=state.call_id) if state.call_id is not None else None

    async def finish_call() -> None:
        try:
            if turns is not None:
                await turns.aclose()  # send the last turns before the call is marked ended
            if state.call_id is not None:
                await api.end_call(call_id=state.call_id, outcome=state.outcome)
        except ToolsApiError:
            logger.warning("could not record call end for call %s", state.call_id)
        finally:
            await api.aclose()

    ctx.add_shutdown_callback(finish_call)

    deepgram_key = settings.secret("deepgram_api_key")
    session = AgentSession[CallState](
        stt=deepgram.STT(model=settings.stt_model, language="en-US", api_key=deepgram_key),
        llm=build_llm(settings),
        tts=deepgram.TTS(model=settings.tts_voice, api_key=deepgram_key),
        # LiveKit's two default filters, then ours: dates and "Dr." read naturally whatever
        # the LLM writes (Deepgram read "December 14" as "December one four").
        tts_text_transforms=["filter_markdown", "filter_emoji", speakable_stream],
        vad=ctx.proc.userdata["vad"],
        turn_handling=TurnHandlingOptions(turn_detection=inference.TurnDetector()),
        userdata=state,
        user_away_timeout=settings.silence_timeout_seconds,
    )
    if turns is not None:
        log_turns(session, turns)
    # Safety net in code: ends the call even if the LLM forgets to call end_call.
    watch_for_silence(
        session, ctx, SilencePolicy(), check_in=SILENCE_CHECK_IN, goodbye=SILENCE_GOODBYE
    )
    await session.start(agent=await build_receptionist(api, state, settings), room=ctx.room)


if __name__ == "__main__":
    cli.run_app(server)
