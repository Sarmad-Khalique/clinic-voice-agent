from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL, make_url

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", extra="ignore")

    app_env: str = "development"
    # Without the password for hosted databases (e.g. Supabase): that goes in DB_PASSWORD, so the
    # URL can be shown and shared while the secret stays in one place.
    database_url: str = "postgresql+psycopg://clinic:clinic@localhost:5433/clinic"
    db_password: SecretStr | None = None
    # Shared secret the agent sends as "Authorization: Bearer <key>". Unset = open (local
    # development only); production refuses to start without it.
    tools_api_key: SecretStr | None = None
    clinic_name: str = "Riverside Family Clinic"
    clinic_timezone: str = "America/New_York"
    # Minimum pg_trgm similarity for a name to count as a match (DOB must match exactly).
    name_match_threshold: float = 0.3
    # Maximum slots returned to the agent per search.
    max_slots_returned: int = 3

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.clinic_timezone)

    @property
    def sqlalchemy_url(self) -> URL:
        """DATABASE_URL with the psycopg driver and DB_PASSWORD filled in.

        A URL object, not a string, so special characters in the password need no escaping.
        """
        url = make_url(self.database_url)
        if url.drivername == "postgresql":
            url = url.set(drivername="postgresql+psycopg")
        if self.db_password is not None:
            url = url.set(password=self.db_password.get_secret_value())
        return url


@lru_cache
def get_settings() -> Settings:
    return Settings()
