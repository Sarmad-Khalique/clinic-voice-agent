from sqlalchemy.orm import Session

from clinic_api.domain.errors import NotFoundError
from clinic_api.models import Base


class Repository[ModelT: Base]:
    """Data access for one aggregate. Repositories never commit; services own transactions."""

    model: type[ModelT]
    not_found: type[NotFoundError] = NotFoundError

    def __init__(self, session: Session) -> None:
        self.session = session

    def get(self, entity_id: int) -> ModelT | None:
        return self.session.get(self.model, entity_id)

    def require(self, entity_id: int) -> ModelT:
        """Like `get`, but raises this repository's domain NotFound error."""
        entity = self.get(entity_id)
        if entity is None:
            raise self.not_found()
        return entity

    def add(self, entity: ModelT) -> ModelT:
        self.session.add(entity)
        self.session.flush()
        return entity
