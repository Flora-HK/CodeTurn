from http import HTTPStatus
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from repairpilot.api.schemas import ErrorDetail, ErrorResponse
from repairpilot.application.errors import ApplicationError
from repairpilot.domain.errors import DomainError, ErrorCode


class ApiError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        status_code: int,
        details: dict[str, Any] | None = None,
    ) -> None:
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details or {}
        super().__init__(message)


def install_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def handle_api_error(request: Request, exc: ApiError) -> JSONResponse:
        return _response(
            request,
            status_code=exc.status_code,
            code=exc.code,
            message=exc.message,
            details=exc.details,
        )

    @app.exception_handler(ApplicationError)
    async def handle_application_error(
        request: Request,
        exc: ApplicationError,
    ) -> JSONResponse:
        status_code = {
            "RUN_NOT_FOUND": 404,
            "ARTIFACT_NOT_FOUND": 404,
            "IDEMPOTENCY_KEY_CONFLICT": 409,
            "APPROVAL_NOT_PENDING": 409,
            "VALIDATION_ERROR": 422,
        }.get(exc.code, 400)
        return _response(
            request,
            status_code=status_code,
            code=exc.code,
            message=str(exc),
        )

    @app.exception_handler(DomainError)
    async def handle_domain_error(request: Request, exc: DomainError) -> JSONResponse:
        status_code = _domain_status(exc.code)
        return _response(
            request,
            status_code=status_code,
            code=exc.code.value,
            message=str(exc),
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        details = {
            "validation": [
                {
                    "loc": list(item.get("loc", ())),
                    "msg": item.get("msg", "invalid value"),
                    "type": item.get("type", "validation_error"),
                }
                for item in exc.errors()
            ]
        }
        return _response(
            request,
            status_code=422,
            code="VALIDATION_ERROR",
            message="request validation failed",
            details=details,
        )

    @app.exception_handler(Exception)
    async def handle_internal_error(request: Request, exc: Exception) -> JSONResponse:
        _ = exc
        return _response(
            request,
            status_code=500,
            code="INTERNAL_ERROR",
            message="internal server error",
        )


def _response(
    request: Request,
    *,
    status_code: int,
    code: str,
    message: str,
    details: dict[str, Any] | None = None,
) -> JSONResponse:
    request_id = getattr(request.state, "request_id", str(uuid4()))
    body = ErrorResponse(
        error=ErrorDetail(
            code=code,
            message=message,
            request_id=request_id,
            details=details or {},
        )
    )
    return JSONResponse(
        status_code=status_code,
        content=body.model_dump(mode="json"),
        headers={"X-Request-ID": request_id},
    )


def _domain_status(code: ErrorCode) -> int:
    if code in {
        ErrorCode.RUN_VERSION_CONFLICT,
        ErrorCode.RUN_LEASE_CONFLICT,
        ErrorCode.RUN_NOT_RESUMABLE,
        ErrorCode.INVALID_TRANSITION,
        ErrorCode.EVENT_SEQUENCE_CONFLICT,
        ErrorCode.CHECKPOINT_INVALID,
    }:
        return HTTPStatus.CONFLICT
    if code in {
        ErrorCode.DATABASE_UNAVAILABLE,
        ErrorCode.WORKSPACE_UNAVAILABLE,
        ErrorCode.SANDBOX_UNAVAILABLE,
    }:
        return HTTPStatus.SERVICE_UNAVAILABLE
    if code in {ErrorCode.DOMAIN_VALIDATION_ERROR, ErrorCode.TOOL_ARGUMENT_INVALID}:
        return HTTPStatus.UNPROCESSABLE_ENTITY
    return HTTPStatus.BAD_REQUEST
