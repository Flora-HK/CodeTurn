import asyncio
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from codeturn.api.routes import (
    artifacts,
    health,
    memories,
    observability,
    sessions,
    workspaces,
)
from codeturn.api.tracing import TraceContextMiddleware
from codeturn.application.memory_service import MemoryService
from codeturn.application.session_service import SessionService
from codeturn.config.settings import Settings, get_settings
from codeturn.domain.errors import DomainError
from codeturn.observability import HttpMetrics
from codeturn.ports.repository_picker import RepositoryPicker


def create_app(
    settings: Settings | None = None,
    *,
    session_service: SessionService | None = None,
    memory_service: MemoryService | None = None,
    repository_picker: RepositoryPicker | None = None,
    lifespan: Callable[[FastAPI], AbstractAsyncContextManager[None]] | None = None,
) -> FastAPI:
    app_settings = settings or get_settings()
    app = FastAPI(title=app_settings.app_name, lifespan=lifespan)
    app.state.settings = app_settings
    app.state.session_service = session_service
    app.state.memory_service = memory_service
    app.state.repository_picker = repository_picker
    app.state.repository_picker_lock = asyncio.Lock()
    app.state.http_metrics = HttpMetrics()
    app.add_middleware(TraceContextMiddleware, metrics=app.state.http_metrics)
    app.include_router(sessions.router, prefix=app_settings.api_prefix)
    app.include_router(memories.router, prefix=app_settings.api_prefix)
    app.include_router(artifacts.router, prefix=app_settings.api_prefix)
    app.include_router(health.router, prefix=app_settings.api_prefix)
    app.include_router(observability.router, prefix=app_settings.api_prefix)
    app.include_router(workspaces.router, prefix=app_settings.api_prefix)

    @app.exception_handler(DomainError)
    async def domain_error_handler(
        request: Request,
        error: DomainError,
    ) -> JSONResponse:
        _ = request
        status = (
            401
            if error.code.value == "UNAUTHORIZED"
            else 404
            if error.code.value.endswith("NOT_FOUND")
            else 409
        )
        return JSONResponse(
            status_code=status,
            content={"error": {"code": error.code.value, "message": str(error)}},
        )

    @app.exception_handler(ValueError)
    async def validation_error_handler(
        request: Request,
        error: ValueError,
    ) -> JSONResponse:
        _ = request
        return JSONResponse(
            status_code=400,
            content={"error": {"code": "VALIDATION_ERROR", "message": str(error)}},
        )

    return app
