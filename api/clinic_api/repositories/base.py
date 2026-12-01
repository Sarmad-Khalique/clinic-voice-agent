from sqlalchemy.orm import Session

from clinic_api.domain.errors import NotFoundError
from clinic_api.models import Base


class Repository[ModelT: Base, KeyT]:
    """Data access for one table, looked up by its primary key.

    Repositories never commit; services own transactions.
    """

    model: type[ModelT]

    def __init__(self, session: Session) -> None:
        self.session = session

    def get(self, key: KeyT) -> ModelT | None:
        return self.session.get(self.model, key)

    def add(self, entity: ModelT) -> ModelT:
        self.session.add(entity)
        self.session.flush()
        return entity


class EntityRepository[ModelT: Base](Repository[ModelT, int]):
    """A business entity with an integer id, where a missing row is a domain error."""

    not_found: type[NotFoundError]

    def require(self, entity_id: int) -> ModelT:
        """Like `get`, but raises this repository's domain NotFound error."""
        entity = self.get(entity_id)
        if entity is None:
            raise self.not_found()
        return entity
