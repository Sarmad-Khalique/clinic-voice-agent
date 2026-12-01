from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from clinic_api.models.base import Base, CreatedAtMixin


class IdempotencyKey(CreatedAtMixin, Base):
    """Remembers which resource a key created, so a retried request returns the same one.

    Stores a reference (not a serialised HTTP response) so the persistence layer stays
    independent of the API's response format.
    """

    __tablename__ = "idempotency_keys"

    key: Mapped[str] = mapped_column(String(200), primary_key=True)
    operation: Mapped[str] = mapped_column(String(50))
    request_hash: Mapped[str] = mapped_column(String(64))
    resource_id: Mapped[int]
