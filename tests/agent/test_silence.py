import asyncio
from dataclasses import dataclass, field
from types import SimpleNamespace

from clinic_agent.silence import SilencePolicy, watch_for_silence


def test_first_silence_checks_in():
    assert SilencePolicy().on_caller_away() == "check_in"


def test_silence_after_check_in_hangs_up():
    policy = SilencePolicy()
    policy.on_caller_away()

    assert policy.on_caller_away() == "hang_up"


def test_caller_speaking_resets_the_count():
    policy = SilencePolicy()
    policy.on_caller_away()
    policy.on_caller_spoke()

    assert policy.on_caller_away() == "check_in"


def test_no_check_ins_hangs_up_straight_away():
    assert SilencePolicy(check_ins=0).on_caller_away() == "hang_up"


# --- wiring, with stand-ins for the LiveKit session and job ----------------------------


@dataclass
class FakeSession:
    handlers: dict = field(default_factory=dict)
    said: list[str] = field(default_factory=list)
    shut_down: bool = False
    away_timer_resets: int = 0

    def on(self, event: str, handler) -> None:
        self.handlers[event] = handler

    def emit_user_state(self, state: str) -> None:
        self.handlers["user_state_changed"](SimpleNamespace(new_state=state))

    def say(self, text: str, **_):
        self.said.append(text)
        done = asyncio.get_running_loop().create_future()
        done.set_result(None)
        return done

    def reset_away_timer(self) -> None:
        self.away_timer_resets += 1

    def shutdown(self, **_) -> None:
        self.shut_down = True


@dataclass
class FakeJob:
    room_deleted: bool = False
    shutdown_reason: str | None = None

    async def delete_room(self) -> None:
        self.room_deleted = True

    def shutdown(self, reason: str = "") -> None:
        self.shutdown_reason = reason


async def settle() -> None:
    for _ in range(5):
        await asyncio.sleep(0)


async def test_silence_checks_in_then_hangs_up():
    session, job = FakeSession(), FakeJob()
    watch_for_silence(session, job, SilencePolicy(), check_in="Still there?", goodbye="Bye.")

    session.emit_user_state("away")
    await settle()
    assert session.said == ["Still there?"]
    assert session.away_timer_resets == 1  # re-arms LiveKit's countdown for the second silence
    assert not session.shut_down

    session.emit_user_state("away")
    await settle()
    assert session.said == ["Still there?", "Bye."]
    assert session.shut_down
    assert job.room_deleted
    assert job.shutdown_reason == "caller_silent"


async def test_caller_answering_the_check_in_keeps_the_call_open():
    session, job = FakeSession(), FakeJob()
    watch_for_silence(session, job, SilencePolicy(), check_in="Still there?", goodbye="Bye.")

    session.emit_user_state("away")
    session.emit_user_state("speaking")
    session.emit_user_state("away")
    await settle()

    assert session.said == ["Still there?", "Still there?"]
    assert not job.room_deleted


# --- the real LiveKit session (no audio, no network) ------------------------------------


async def test_real_session_hangs_up_after_an_unanswered_check_in():
    """Regression: LiveKit reports "away" only once, so the goodbye never came (call 6 of the
    deployed test round sat silent for over a minute). The fake above can't catch that, because
    it emits whatever we tell it to; this runs LiveKit's own away timer."""
    from livekit.agents import Agent, AgentSession, llm

    job = FakeJob()
    said: list[str] = []
    async with AgentSession(user_away_timeout=0.2) as session:
        session.on(
            "conversation_item_added",
            lambda ev: isinstance(ev.item, llm.ChatMessage) and said.append(ev.item.text_content),
        )
        watch_for_silence(session, job, SilencePolicy(), check_in="Still there?", goodbye="Bye.")
        await session.start(Agent(instructions="test"))

        for _ in range(40):  # up to 2 s; the whole sequence takes about 0.4 s
            if job.shutdown_reason:
                break
            await asyncio.sleep(0.05)

    assert said == ["Still there?", "Bye."]
    assert job.room_deleted
    assert job.shutdown_reason == "caller_silent"
