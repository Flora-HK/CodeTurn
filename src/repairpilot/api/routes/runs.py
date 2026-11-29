from pathlib import Path
from typing import Annotated, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse

from repairpilot.api.auth import require_operator_token
from repairpilot.api.errors import ApiError
from repairpilot.api.projections import event_response, run_response
from repairpilot.api.schemas import (
    ApprovalDecisionRequest,
    CancelRunRequest,
    CreateRunRequest,
    ResumeRunRequest,
    RunResponse,
)
from repairpilot.api.streaming import PublicEventStreamer
from repairpilot.application.runs import RunService

router = APIRouter(
    prefix="/agent/runs",
    dependencies=[Depends(require_operator_token)],
)
IdempotencyHeader = Annotated[str | None, Header(alias="Idempotency-Key")]


@router.post("", status_code=201)
async def create_run(
    body: CreateRunRequest,
    request: Request,
    idempotency_key: IdempotencyHeader = None,
) -> JSONResponse:
    key = _idempotency_key(idempotency_key)
    service = _service(request)
    _provider_profile(request, body.provider_profile)
    local_path = _local_path(request, body)
    result = await service.create(body.to_command(local_path=local_path), idempotency_key=key)
    return JSONResponse(
        status_code=201,
        content=run_response(result.run).model_dump(mode="json"),
    )


@router.post("/start", status_code=202, response_model=RunResponse)
async def start_run(
    body: CreateRunRequest,
    request: Request,
    idempotency_key: IdempotencyHeader = None,
) -> JSONResponse:
    key = _idempotency_key(idempotency_key)
    service = _service(request)
    _provider_profile(request, body.provider_profile)
    local_path = _local_path(request, body)
    result = await service.start(body.to_command(local_path=local_path), idempotency_key=key)
    return JSONResponse(
        status_code=202,
        content=run_response(result.run).model_dump(mode="json"),
    )


@router.get("/{run_id}")
async def get_run(run_id: UUID, request: Request):
    return run_response(await _service(request).get(run_id))


@router.get("/{run_id}/events")
async def list_events(
    run_id: UUID,
    request: Request,
    after_sequence: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
):
    events = await _service(request).list_events(
        run_id,
        after_sequence=after_sequence,
        limit=limit,
    )
    return [event_response(event) for event in events]


@router.get(
    "/{run_id}/events/stream",
    responses={
        200: {
            "content": {
                "text/event-stream": {
                    "schema": {"type": "string"},
                }
            },
            "description": "Server-sent public event stream",
        }
    },
)
async def stream_events(
    run_id: UUID,
    request: Request,
    after_sequence: Annotated[int, Query(ge=0)] = 0,
) -> StreamingResponse:
    service = _service(request)
    await service.get(run_id)
    streamer = PublicEventStreamer(service)
    return StreamingResponse(
        streamer.stream(run_id, after_sequence=after_sequence),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/{run_id}/cancel")
async def cancel_run(
    run_id: UUID,
    body: CancelRunRequest,
    request: Request,
    idempotency_key: IdempotencyHeader = None,
):
    result = await _service(request).cancel(
        run_id,
        expected_version=body.expected_run_version,
        reason=body.reason,
        idempotency_key=_idempotency_key(idempotency_key),
    )
    return run_response(result.run)


@router.post("/{run_id}/approval", status_code=202, response_model=RunResponse)
async def decide_approval(
    run_id: UUID,
    body: ApprovalDecisionRequest,
    request: Request,
    idempotency_key: IdempotencyHeader = None,
):
    result = await _service(request).decide_approval(
        run_id,
        approval_request_id=body.approval_request_id,
        decision=body.decision,
        expected_version=body.expected_run_version,
        reason=body.reason,
        idempotency_key=_idempotency_key(idempotency_key),
    )
    return JSONResponse(
        status_code=202,
        content=run_response(result.run).model_dump(mode="json"),
    )


@router.post("/{run_id}/resume")
async def resume_run(
    run_id: UUID,
    body: ResumeRunRequest,
    request: Request,
    idempotency_key: IdempotencyHeader = None,
):
    result = await _service(request).resume(
        run_id,
        expected_version=body.expected_run_version,
        idempotency_key=_idempotency_key(idempotency_key),
    )
    return run_response(result.run)


def _service(request: Request) -> RunService:
    service = request.app.state.run_service
    if service is None:
        raise ApiError(
            "SERVICE_NOT_READY",
            "run service is not configured",
            status_code=503,
        )
    return cast(RunService, service)


def _idempotency_key(value: str | None) -> str:
    if value is None:
        raise ApiError(
            "IDEMPOTENCY_KEY_MISSING",
            "Idempotency-Key header is required",
            status_code=400,
        )
    return value


def _local_path(request: Request, body: CreateRunRequest) -> Path | None:
    if body.repository.kind.value != "LOCAL_PATH":
        return None
    root = request.app.state.settings.allowed_workspace_root
    if root is None or body.repository.path is None:
        raise ApiError(
            "WORKSPACE_NOT_ALLOWED",
            "local repository path is not allowed",
            status_code=400,
        )
    relative = Path(body.repository.path)
    if relative.is_absolute() or ".." in relative.parts:
        raise ApiError(
            "WORKSPACE_NOT_ALLOWED",
            "local repository path is not allowed",
            status_code=400,
        )
    root = root.resolve()
    candidate = (root / relative).resolve()
    if not candidate.is_relative_to(root):
        raise ApiError(
            "WORKSPACE_NOT_ALLOWED",
            "local repository path is not allowed",
            status_code=400,
        )
    return relative


def _provider_profile(request: Request, profile: str) -> None:
    if profile not in request.app.state.provider_profiles:
        raise ApiError(
            "VALIDATION_ERROR",
            "provider profile is not available",
            status_code=422,
        )
