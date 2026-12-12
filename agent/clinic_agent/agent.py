"""The LiveKit Agent: exposes ReceptionistActions to the LLM as function tools.

Each tool is a thin delegation. The docstrings are what the LLM reads to decide when and
how to call a tool, so they describe intent and argument formats, not implementation.

While a tool works, the caller hears something: a filler when the LLM starts a lookup
without speaking (llm_node), and one "still looking" line if the tool is slow.
"""

from collections.abc import AsyncIterable, AsyncIterator, Awaitable, Callable

from livekit.agents import Agent, FlushSentinel, ModelSettings, function_tool, llm
from livekit.agents.beta.tools import EndCallTool

from clinic_agent.fillers import PhraseRotation, run_with_reminder
from clinic_agent.prompts.receptionist import LOOKUP_FILLERS, STILL_WORKING, greeting
from clinic_agent.tools.actions import ReceptionistActions

# Read-only tools where "let me check" fits. Not the booking (its first call is a read-back)
# or messages: a caller interrupting a filler also cuts off the reply after it, and a write
# must be confirmed out loud.
LOOKUP_TOOLS = frozenset({"find_patient", "list_available_slots"})

type LlmOutput = llm.ChatChunk | str | FlushSentinel


async def speak_before_silent_lookups(
    chunks: AsyncIterable[LlmOutput],
    *,
    lookup_tools: frozenset[str],
    filler: Callable[[], str],
) -> AsyncIterator[LlmOutput]:
    """Pass the LLM's output through; if it called a lookup without saying anything, add a
    filler and flush it so text-to-speech starts while the tool runs."""
    spoke = False
    looked_up = False
    async for chunk in chunks:
        if isinstance(chunk, str):
            spoke = spoke or bool(chunk.strip())
        elif isinstance(chunk, llm.ChatChunk) and chunk.delta:
            spoke = spoke or bool((chunk.delta.content or "").strip())
            looked_up = looked_up or any(c.name in lookup_tools for c in chunk.delta.tool_calls)
        yield chunk

    if looked_up and not spoke:
        yield filler() + " "
        yield FlushSentinel()


class Receptionist(Agent):
    def __init__(
        self,
        *,
        instructions: str,
        actions: ReceptionistActions,
        clinic_name: str,
        still_working_after: float,
    ) -> None:
        super().__init__(
            instructions=instructions,
            tools=[
                EndCallTool(
                    extra_description=(
                        "Also call when the caller has nothing else or thanks you to wrap up."
                    ),
                    end_instructions="Say a short, friendly goodbye.",
                    ignore_on_enter=True,
                )
            ],
        )
        self._actions = actions
        self._greeting = greeting(clinic_name)
        self._fillers = PhraseRotation(LOOKUP_FILLERS)
        self._still_working_after = still_working_after

    async def on_enter(self) -> None:
        # A fixed greeting is instant (no LLM round trip) and the caller can talk over it.
        self.session.say(self._greeting, allow_interruptions=True)

    async def llm_node(
        self, chat_ctx: llm.ChatContext, tools: list[llm.Tool], model_settings: ModelSettings
    ) -> AsyncIterator[LlmOutput]:
        async for chunk in speak_before_silent_lookups(
            Agent.default.llm_node(self, chat_ctx, tools, model_settings),
            lookup_tools=LOOKUP_TOOLS,
            filler=self._fillers.next,
        ):
            yield chunk

    async def _while_working[T](self, work: Awaitable[T]) -> T:
        """Run a tool's work; say STILL_WORKING once if it takes a while."""
        return await run_with_reminder(
            work, after=self._still_working_after, remind=self._say_still_working
        )

    def _say_still_working(self) -> None:
        # Not interruptible: an interrupted line inside a tool would also drop the tool's
        # spoken result. Kept out of the chat history so the LLM doesn't repeat it.
        self.session.say(STILL_WORKING, allow_interruptions=False, add_to_chat_ctx=False)

    @function_tool
    async def find_patient(self, full_name: str, date_of_birth: str) -> str:
        """Verify the caller's identity. Call before booking anything.

        Args:
            full_name: The caller's first and last name as they said it.
            date_of_birth: The caller's date of birth in YYYY-MM-DD format.
        """
        return await self._while_working(
            self._actions.identify(full_name=full_name, date_of_birth=date_of_birth)
        )

    @function_tool
    async def list_available_slots(
        self,
        start_date: str,
        end_date: str | None = None,
        doctor_id: int | None = None,
        earliest_time: str | None = None,
        latest_time: str | None = None,
    ) -> str:
        """Find free appointment times. Returns at most three options.

        Args:
            start_date: First day to search, YYYY-MM-DD.
            end_date: Last day to search, YYYY-MM-DD. Omit to search a single day.
            doctor_id: Only this doctor's slots. Omit for any doctor.
            earliest_time: Earliest start time, 24-hour HH:MM, e.g. 12:00 for afternoons.
            latest_time: Start times must be before this, 24-hour HH:MM.
        """
        return await self._while_working(
            self._actions.find_slots(
                start_date=start_date,
                end_date=end_date,
                doctor_id=doctor_id,
                earliest_time=earliest_time,
                latest_time=latest_time,
            )
        )

    @function_tool
    async def book_appointment(self, slot_id: int) -> str:
        """Book a slot for the verified caller, in two steps.

        Call it when the caller picks a time: it returns a read-back to confirm with them.
        After they say yes, call it again with the same slot_id to make the booking.

        Args:
            slot_id: The slot number from list_available_slots.
        """
        return await self._while_working(
            self._actions.book(slot_id=slot_id, caller_turn=self._caller_turns())
        )

    def _caller_turns(self) -> int:
        """How many times the caller has spoken so far (works for voice and text input)."""
        return sum(
            1 for item in self.chat_ctx.items if item.type == "message" and item.role == "user"
        )

    @function_tool
    async def take_message(self, name: str, note: str, phone: str | None = None) -> str:
        """Leave a callback message for clinic staff.

        Args:
            name: The caller's name.
            note: What the caller needs, in one or two sentences.
            phone: The phone number the caller gave for the callback, digits only. Never a
                date or other number. Omit to use the number they are calling from.
        """
        return await self._while_working(
            self._actions.take_message(name=name, note=note, phone=phone)
        )
