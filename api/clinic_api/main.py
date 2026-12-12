from fastapi import FastAPI

from clinic_api.api.errors import register_error_handlers
from clinic_api.api.routers import (
    appointments,
    calls,
    messages,
    patients,
    providers,
    reports,
    slots,
)


def create_app() -> FastAPI:
    app = FastAPI(title="Clinic tools API")
    register_error_handlers(app)
    for module in (patients, providers, slots, appointments, messages, calls, reports):
        app.include_router(module.router)

    @app.get("/health", tags=["health"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
