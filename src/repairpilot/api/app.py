from fastapi import FastAPI

from repairpilot.api.middleware import request_id_middleware
from repairpilot.api.routes import health
from repairpilot.config.settings import Settings, get_settings


def create_app(settings: Settings | None = None) -> FastAPI:
    app_settings = settings or get_settings()
    app = FastAPI(title=app_settings.app_name)
    app.middleware("http")(request_id_middleware)
    app.include_router(health.router, prefix=app_settings.api_prefix)
    return app
