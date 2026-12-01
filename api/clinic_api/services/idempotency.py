import hashlib
import json
from typing import Any

from sqlalchemy.orm import Session

from clinic_api.domain.errors import IdempotencyKeyReused
from clinic_api.models import IdempotencyKey
from clinic_api.repositories import IdempotencyRepository


def _fingerprint(payload: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


class IdempotencyGuard:
    """Makes a state-changing operation safe to retry.

    Usage inside one transaction:
        if (previous_id := guard.previous_result(...)) is not None: return load(previous_id)
        ... do the work ...
        guard.remember(..., resource_id=new.id)
    """

    def __init__(self, session: Session) -> None:
        self._repo = IdempotencyRepository(session)

    def previous_result(self, *, key: str, operation: str, payload: dict[str, Any]) -> int | None:
        """Id of the resource this key already produced, or None if the key is new.

        Raises IdempotencyKeyReused if the key was used for a different operation/payload.
        Holds a lock on the key until the transaction ends.
        """
        self._repo.lock(key)
        stored = self._repo.get(key)
        if stored is None:
            return None
        if stored.operation != operation or stored.request_hash != _fingerprint(payload):
            raise IdempotencyKeyReused()
        return stored.resource_id

    def remember(
        self, *, key: str, operation: str, payload: dict[str, Any], resource_id: int
    ) -> None:
        self._repo.add(
            IdempotencyKey(
                key=key,
                operation=operation,
                request_hash=_fingerprint(payload),
                resource_id=resource_id,
            )
        )
