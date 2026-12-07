"""The LiveKit Agent: exposes ReceptionistActions to the LLM as function tools.

Each tool is a thin delegation. The docstrings are what the LLM reads to decide when and
how to call a tool, so they describe intent and argument formats, not implementation.
"""

from livekit.agents import Agent, function_tool
from livekit.agents.beta.tools import EndCallTool

from clinic_agent.prompts.receptionist import greeting
from clinic_agent.tools.actions import ReceptionistActions


class Receptionist(Agent):
    def __init__(
        self, *, instructions: str, actions: ReceptionistActions, clinic_name: str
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

    async def on_enter(self) -> None:
        # A fixed greeting is instant (no LLM round trip) and the caller can talk over it.
        self.session.say(self._greeting, allow_interruptions=True)

    @function_tool
    async def find_patient(self, full_name: str, date_of_birth: str) -> str:
        """Verify the caller's identity. Call before booking anything.

        Args:
            full_name: The caller's first and last name as they said it.
            date_of_birth: The caller's date of birth in YYYY-MM-DD format.
        """
        return await self._actions.identify(full_name=full_name, date_of_birth=date_of_birth)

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
        return await self._actions.find_slots(
            start_date=start_date,
            end_date=end_date,
            doctor_id=doctor_id,
            earliest_time=earliest_time,
            latest_time=latest_time,
        )

    @function_tool
    async def book_appointment(self, slot_id: int) -> str:
        """Book a slot for the verified caller, in two steps.

        Call it when the caller picks a time: it returns a read-back to confirm with them.
        After they say yes, call it again with the same slot_id to make the booking.

        Args:
            slot_id: The slot number from list_available_slots.
        """
        return await self._actions.book(slot_id=slot_id, caller_turn=self._caller_turns())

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
        return await self._actions.take_message(name=name, note=note, phone=phone)
