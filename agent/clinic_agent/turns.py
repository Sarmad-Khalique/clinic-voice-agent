"""Per-turn transcript and latency, logged to the tools API without slowing the call.

Plain Python (no LiveKit): main.py feeds it each conversation message's role, text and
LiveKit's per-turn metrics (seconds); this turns them into `call_turns` rows (milliseconds).
"""

import asyncio
import logging
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from typing import Protocol

from clinic_agent.clients.tools_api import ToolsApiError

logger = logging.getLogger("clinic_agent.turns")

LOGGED_ROLES = frozenset({"user", "assistant"})


@dataclass(frozen=True)
class TurnRecord:
    role: str
    text: str
    # caller stops speaking -> agent audio starts
    e2e_latency_ms: int | None = None
    # LLM request -> first token
    llm_ttft_ms: int | None = None
    # first text into TTS -> first audio out
    tts_ttfb_ms: int | None = None


def _ms(seconds: float | None) -> int | None:
    if seconds is None or seconds < 0:
        return None
    return round(seconds * 1000)


def turn_from_message(role: str, text: str, metrics: Mapping[str, float]) -> TurnRecord | None:
    """A row for `call_turns`, or None for messages that aren't part of the conversation."""
    if role not in LOGGED_ROLES or not text.strip():
        return None
    if role == "user":
        return TurnRecord(role=role, text=text)
    return TurnRecord(
        role=role,
        text=text,
        e2e_latency_ms=_ms(metrics.get("e2e_latency")),
        llm_ttft_ms=_ms(metrics.get("llm_node_ttft")),
        tts_ttfb_ms=_ms(metrics.get("tts_node_ttfb")),
    )


class TurnSink(Protocol):
    async def log_turn(
        self,
        *,
        call_id: int,
        role: str,
        text: str,
        e2e_latency_ms: int | None,
        llm_ttft_ms: int | None,
        tts_ttfb_ms: int | None,
    ) -> None: ...


class TurnLogger:
    """Sends turns one at a time, in order, from a background task.

    `record` never waits on the network, so a slow or failing API can't add latency to the
    call it is measuring. A turn that fails to send is logged and dropped: losing one row
    beats retrying a non-idempotent insert and storing it twice.
    """

    def __init__(self, api: TurnSink, *, call_id: int) -> None:
        self._api = api
        self._call_id = call_id
        self._queue: asyncio.Queue[TurnRecord] = asyncio.Queue()
        self._closed = False
        self._worker = asyncio.create_task(self._send_all())

    def record(self, turn: TurnRecord) -> None:
        if not self._closed:
            self._queue.put_nowait(turn)

    async def aclose(self, *, timeout: float = 10.0) -> None:
        """Send what's queued (up to `timeout` seconds), then stop."""
        self._closed = True
        try:
            await asyncio.wait_for(self._queue.join(), timeout)
        except TimeoutError:
            logger.warning("gave up on %d unsent turn(s)", self._queue.qsize())
        self._worker.cancel()

    async def _send_all(self) -> None:
        while True:
            turn = await self._queue.get()
            try:
                await self._api.log_turn(call_id=self._call_id, **asdict(turn))
            except ToolsApiError:
                logger.warning("could not log a %s turn for call %s", turn.role, self._call_id)
            finally:
                self._queue.task_done()
