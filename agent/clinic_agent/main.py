"""Entrypoint: wires the voice pipeline and the call record for each call.

uv run python -m clinic_agent.main download-files   # once: VAD + turn-detector weights
uv run python -m clinic_agent.main console          # talk to it locally (Ctrl+T: text mode)
"""

import logging
from datetime import datetime

from livekit.agents import (
    AgentServer,
    AgentSession,
    JobContext,
    JobProcess,
    TurnHandlingOptions,
    cli,
    inference,
)
from livekit.plugins import deepgram, google, silero

from clinic_agent.agent import Receptionist
from clinic_agent.clients.tools_api import ToolsApiClient, ToolsApiError
from clinic_agent.config import AgentSettings, get_settings
from clinic_agent.prompts.receptionist import build_instructions
from clinic_agent.state import CallState
from clinic_agent.tools.actions import ReceptionistActions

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
        instructions=instructions, actions=actions, clinic_name=settings.clinic_name
    )


def build_llm(settings: AgentSettings) -> google.LLM:
    return google.LLM(model=settings.llm_model, api_key=settings.secret("google_api_key"))


def prewarm(proc: JobProcess) -> None:
    proc.userdata["vad"] = silero.VAD.load()


server = AgentServer()
server.setup_fnc = prewarm


@server.rtc_session()
async def entrypoint(ctx: JobContext) -> None:
    settings = get_settings()
    api = ToolsApiClient.from_settings(settings)
    state = CallState()  # caller_number comes from the SIP participant in the telephony step

    try:
        state.call_id = await api.start_call(from_number=state.caller_number)
    except ToolsApiError:
        logger.warning("could not record call start; continuing without a call record")

    async def finish_call() -> None:
        try:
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
        vad=ctx.proc.userdata["vad"],
        turn_handling=TurnHandlingOptions(turn_detection=inference.TurnDetector()),
        userdata=state,
    )
    await session.start(agent=await build_receptionist(api, state, settings), room=ctx.room)


if __name__ == "__main__":
    cli.run_app(server)
