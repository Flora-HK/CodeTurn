from collections.abc import Awaitable, Callable

from fastapi import FastAPI

from repairpilot.api.errors import install_exception_handlers
from repairpilot.api.middleware import request_id_middleware
from repairpilot.api.routes import health
from repairpilot.application.runs import RunService
from repairpilot.config.settings import Settings, get_settings

ReadinessProbe = Callable[[], Awaitable[bool]]


def create_app(
    settings: Settings | None = None,
    run_service: RunService | None = None,
    readiness_probe: ReadinessProbe | None = None,
) -> FastAPI:
    app_settings = settings or get_settings()
    app = FastAPI(title=app_settings.app_name)
    app.state.settings = app_settings
    app.state.run_service = run_service
    app.state.readiness_probe = readiness_probe
    app.middleware("http")(request_id_middleware)
    install_exception_handlers(app)
    app.include_router(health.router, prefix=app_settings.api_prefix)
    return app
