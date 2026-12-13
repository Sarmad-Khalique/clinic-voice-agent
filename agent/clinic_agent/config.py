from functools import lru_cache
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]

type LlmProvider = Literal["google", "openai"]
type ReasoningEffort = Literal["none", "minimal", "low", "medium", "high"]

# Small, fast models: a voice turn can't wait for a large one.
DEFAULT_LLM_MODELS: dict[LlmProvider, str] = {
    "google": "gemini-3.5-flash-lite",
    "openai": "gpt-6-luna",
}


class AgentSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", extra="ignore")

    app_env: str = "development"

    # Tools API
    api_base_url: str = "http://localhost:8000"
    api_timeout_seconds: float = 3.0
    # Extra attempts for safe-to-repeat requests (reads, idempotent booking).
    api_retries: int = 1
    # Must match the API's TOOLS_API_KEY; sent as a Bearer token. Unset for a local open API.
    tools_api_key: SecretStr | None = None

    # Clinic
    clinic_name: str = "Riverside Family Clinic"
    clinic_timezone: str = "America/New_York"
    max_identification_attempts: int = 2
    # Caller silent this long -> "Are you still there?"; silent again -> goodbye and hang up.
    # 15 s felt far too long on a test call that was silent from the start.
    silence_timeout_seconds: float = 8.0
    # A tool call still running this long -> "Still looking into that..." (once).
    still_working_after_seconds: float = 2.5

    # Models and provider keys (SecretStr keeps keys out of logs and reprs)
    llm_provider: LlmProvider = "google"
    # None -> the chosen provider's default (DEFAULT_LLM_MODELS).
    llm_model: str | None = None
    stt_model: str = "nova-3"
    tts_voice: str = "aura-2-andromeda-en"
    google_api_key: SecretStr | None = None
    openai_api_key: SecretStr | None = None
    # GPT-5/6 models think before answering. Not "none": Luna then calls the wrong tools
    # (e.g. end_call on "I'd like to book"). Higher = slower turns.
    openai_reasoning_effort: ReasoningEffort = "low"
    deepgram_api_key: SecretStr | None = None

    # LiveKit Cloud (needed for real calls; console mode works without them)
    livekit_url: str | None = None
    livekit_api_key: SecretStr | None = None
    livekit_api_secret: SecretStr | None = None
    # Must match room_config.agents[].agent_name in infra/livekit/dispatch-rule.json.
    agent_name: str = "clinic-receptionist"
    # How long to wait for the phone caller to appear in the room before giving up.
    caller_join_timeout_seconds: float = 20.0

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.clinic_timezone)

    @property
    def llm_model_name(self) -> str:
        return self.llm_model or DEFAULT_LLM_MODELS[self.llm_provider]

    def optional_secret(self, name: str) -> str | None:
        value: SecretStr | None = getattr(self, name)
        return value.get_secret_value() if value is not None else None

    def secret(self, name: str) -> str:
        """The plain value of a required key, with a clear error if it's missing."""
        value = self.optional_secret(name)
        if value is None:
            raise RuntimeError(f"{name.upper()} is not set (add it to .env)")
        return value


@lru_cache
def get_settings() -> AgentSettings:
    return AgentSettings()
