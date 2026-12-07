from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", extra="ignore")

    app_env: str = "development"
    database_url: str = "postgresql+psycopg://clinic:clinic@localhost:5433/clinic"
    clinic_name: str = "Riverside Family Clinic"
    clinic_timezone: str = "America/New_York"
    # Minimum pg_trgm similarity for a name to count as a match (DOB must match exactly).
    name_match_threshold: float = 0.3
    # Maximum slots returned to the agent per search.
    max_slots_returned: int = 3

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.clinic_timezone)


@lru_cache
def get_settings() -> Settings:
    return Settings()
