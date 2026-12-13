from fastapi import Depends, FastAPI

from clinic_api.api.auth import require_api_key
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
from clinic_api.config import Settings, get_settings


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    if settings.app_env == "production" and settings.tools_api_key is None:
        raise RuntimeError("TOOLS_API_KEY must be set in production")

    app = FastAPI(title="Clinic tools API")
    register_error_handlers(app)
    for module in (patients, providers, slots, appointments, messages, calls, reports):
        app.include_router(module.router, dependencies=[Depends(require_api_key)])

    # Open: the hosting platform's health check has no key.
    @app.get("/health", tags=["health"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
