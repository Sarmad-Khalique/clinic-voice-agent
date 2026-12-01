"""Maps domain error categories to HTTP status codes. The only place that knows both."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from clinic_api.domain.errors import ConflictError, DomainError, InvalidRequestError, NotFoundError

_STATUS_BY_CATEGORY: dict[type[DomainError], int] = {
    NotFoundError: 404,
    ConflictError: 409,
    InvalidRequestError: 422,
}


def status_for(error: DomainError) -> int:
    for category, status in _STATUS_BY_CATEGORY.items():
        if isinstance(error, category):
            return status
    return 400


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(DomainError)
    async def handle_domain_error(_: Request, exc: DomainError) -> JSONResponse:
        return JSONResponse(status_code=status_for(exc), content={"detail": exc.code})
