from sqlalchemy import func, select

from clinic_api.models import IdempotencyKey
from clinic_api.repositories.base import Repository


class IdempotencyRepository(Repository[IdempotencyKey, str]):
    """Keyed by the idempotency key string. A missing key is normal (first attempt)."""

    model = IdempotencyKey

    def lock(self, key: str) -> None:
        """Serialise concurrent requests sharing a key until the transaction ends."""
        self.session.execute(select(func.pg_advisory_xact_lock(func.hashtext(key))))
