from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class AgentSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", extra="ignore")

    app_env: str = "development"

    # Tools API
    api_base_url: str = "http://localhost:8000"
    api_timeout_seconds: float = 3.0
    # Extra attempts for safe-to-repeat requests (reads, idempotent booking).
    api_retries: int = 1

    # Clinic
    clinic_name: str = "Riverside Family Clinic"
    clinic_timezone: str = "Asia/Karachi"
    max_identification_attempts: int = 2

    # Models and provider keys (SecretStr keeps keys out of logs and reprs)
    llm_model: str = "gemini-3.5-flash-lite"
    stt_model: str = "nova-3"
    tts_voice: str = "aura-2-andromeda-en"
    google_api_key: SecretStr | None = None
    deepgram_api_key: SecretStr | None = None

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.clinic_timezone)

    def secret(self, name: str) -> str:
        """The plain value of a required key, with a clear error if it's missing."""
        value: SecretStr | None = getattr(self, name)
        if value is None:
            raise RuntimeError(f"{name.upper()} is not set (add it to .env)")
        return value.get_secret_value()


@lru_cache
def get_settings() -> AgentSettings:
    return AgentSettings()
