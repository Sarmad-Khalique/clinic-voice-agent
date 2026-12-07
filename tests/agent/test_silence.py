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

    def on(self, event: str, handler) -> None:
        self.handlers[event] = handler

    def emit_user_state(self, state: str) -> None:
        self.handlers["user_state_changed"](SimpleNamespace(new_state=state))

    def say(self, text: str, **_):
        self.said.append(text)
        done = asyncio.get_running_loop().create_future()
        done.set_result(None)
        return done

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
