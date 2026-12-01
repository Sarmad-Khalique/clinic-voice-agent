from sqlalchemy import func, select
from sqlalchemy.orm import Session

from clinic_api.models import IdempotencyKey


class IdempotencyRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def lock(self, key: str) -> None:
        """Serialise concurrent requests sharing a key until the transaction ends."""
        self.session.execute(select(func.pg_advisory_xact_lock(func.hashtext(key))))

    def get(self, key: str) -> IdempotencyKey | None:
        return self.session.get(IdempotencyKey, key)

    def add(self, record: IdempotencyKey) -> None:
        self.session.add(record)
        self.session.flush()
