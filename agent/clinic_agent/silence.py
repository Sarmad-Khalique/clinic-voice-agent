"""What to do when the caller goes quiet. Plain Python; main.py wires it to LiveKit events.

This is also the safety net for a forgotten end_call: if the LLM says goodbye without hanging
up, the line goes quiet, and this policy ends the call in code.
"""

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any, Literal, Protocol

SilenceAction = Literal["check_in", "hang_up"]


class _Session(Protocol):
    """The parts of livekit's AgentSession this module uses."""

    def on(self, event: str, callback: Callable[[Any], None]) -> Any: ...
    def say(self, text: str, *, allow_interruptions: bool = ...) -> Awaitable[Any]: ...
    def reset_away_timer(self) -> None: ...
    def shutdown(self) -> None: ...


class _Job(Protocol):
    """The parts of livekit's JobContext this module uses."""

    def delete_room(self) -> Awaitable[Any]: ...
    def shutdown(self, reason: str = ...) -> None: ...


class SilencePolicy:
    def __init__(self, *, check_ins: int = 1) -> None:
        self._check_ins = check_ins
        self._used = 0

    def on_caller_away(self) -> SilenceAction:
        """The caller has been silent for the away timeout."""
        if self._used < self._check_ins:
            self._used += 1
            return "check_in"
        return "hang_up"

    def on_caller_spoke(self) -> None:
        self._used = 0


def watch_for_silence(
    session: _Session, job: _Job, policy: SilencePolicy, *, check_in: str, goodbye: str
) -> None:
    """Check in once when the caller goes quiet; if they stay quiet, say goodbye and hang up.

    Uses fixed phrases (no LLM call), so it still works when the LLM is failing.
    """
    tasks: set[asyncio.Task[None]] = set()  # keep references so tasks aren't garbage-collected

    async def hang_up() -> None:
        await session.say(goodbye, allow_interruptions=False)
        session.shutdown()
        await job.delete_room()  # disconnects the caller (SIP participant) too
        job.shutdown(reason="caller_silent")

    def on_user_state_changed(event: Any) -> None:
        if event.new_state == "speaking":
            policy.on_caller_spoke()
        elif event.new_state == "away":
            if policy.on_caller_away() == "check_in":
                session.say(check_in)
                # LiveKit reports "away" only once and then leaves the caller there. Put them
                # back to listening so the countdown restarts after the check-in; otherwise the
                # second silence never arrives and the call never ends (found in a test call).
                session.reset_away_timer()
            else:
                task = asyncio.create_task(hang_up())
                tasks.add(task)
                task.add_done_callback(tasks.discard)

    session.on("user_state_changed", on_user_state_changed)
