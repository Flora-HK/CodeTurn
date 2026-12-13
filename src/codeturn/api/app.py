import asyncio
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from codeturn.api.errors import public_error_body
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
from codeturn.domain.tracing import current_trace_id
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
        trace_id = current_trace_id()
        status = (
            401
            if error.code.value == "UNAUTHORIZED"
            else 404
            if error.code.value.endswith("NOT_FOUND")
            else 409
        )
        return JSONResponse(
            status_code=status,
            content=public_error_body(
                code=error.code.value,
                request_id=str(trace_id) if trace_id is not None else None,
            ),
        )

    @app.exception_handler(ValueError)
    async def validation_error_handler(
        request: Request,
        error: ValueError,
    ) -> JSONResponse:
        _ = request
        trace_id = current_trace_id()
        return JSONResponse(
            status_code=400,
            content=public_error_body(
                code="VALIDATION_ERROR",
                request_id=str(trace_id) if trace_id is not None else None,
            ),
        )

    @app.exception_handler(Exception)
    async def unhandled_error_handler(
        request: Request,
        error: Exception,
    ) -> JSONResponse:
        _ = request, error
        trace_id = current_trace_id()
        return JSONResponse(
            status_code=500,
            content=public_error_body(
                code="INTERNAL_ERROR",
                request_id=str(trace_id) if trace_id is not None else None,
            ),
        )

    return app
