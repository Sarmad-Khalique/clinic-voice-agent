from sqlalchemy.orm import Session

from clinic_api.models import Provider
from clinic_api.repositories import ProviderRepository


class ProviderService:
    def __init__(self, session: Session) -> None:
        self._providers = ProviderRepository(session)

    def list_all(self) -> list[Provider]:
        """All doctors, by name. The agent lists them so the LLM never guesses an id."""
        return self._providers.list_all()
