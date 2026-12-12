"""What the receptionist says while it works, so the caller never sits in silence.

Plain Python (no LiveKit) so it can be tested directly; agent.py wires it to the session.
"""

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from itertools import cycle


class PhraseRotation:
    """Cycles through phrases so the caller doesn't hear the same one twice in a row."""

    def __init__(self, phrases: Sequence[str]) -> None:
        if not phrases:
            raise ValueError("PhraseRotation needs at least one phrase")
        self._phrases = cycle(phrases)

    def next(self) -> str:
        return next(self._phrases)


async def run_with_reminder[T](
    work: Awaitable[T], *, after: float, remind: Callable[[], object]
) -> T:
    """Await `work`; if it's still running `after` seconds later, call `remind` once.

    The timer is cancelled however `work` ends (result, error or cancellation), so a late
    "still looking" can never follow the answer.
    """
    timer = asyncio.get_running_loop().call_later(after, remind)
    try:
        return await work
    finally:
        timer.cancel()
