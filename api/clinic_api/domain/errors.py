"""Business errors. No HTTP here: the API layer maps each category to a status code.

Every error has a stable machine-readable `code` the voice agent can branch on.
"""


class DomainError(Exception):
    code = "domain_error"

    def __init__(self, message: str | None = None) -> None:
        super().__init__(message or self.code)


# --- categories ----------------------------------------------------------------------


class NotFoundError(DomainError):
    code = "not_found"


class ConflictError(DomainError):
    code = "conflict"


class InvalidRequestError(DomainError):
    code = "invalid_request"


# --- concrete errors -----------------------------------------------------------------


class PatientNotFound(NotFoundError):
    code = "patient_not_found"


class SlotNotFound(NotFoundError):
    code = "slot_not_found"


class ProviderNotFound(NotFoundError):
    code = "provider_not_found"


class AppointmentNotFound(NotFoundError):
    code = "appointment_not_found"


class CallNotFound(NotFoundError):
    code = "call_not_found"


class SlotUnavailable(ConflictError):
    """The slot is already booked or already in the past."""

    code = "slot_unavailable"


class IdempotencyKeyReused(InvalidRequestError):
    """The key was already used for a different request."""

    code = "idempotency_key_reused"


class InvalidDateRange(InvalidRequestError):
    code = "end_date_before_start_date"
