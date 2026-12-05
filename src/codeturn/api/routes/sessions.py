from pathlib import PurePosixPath
from typing import Annotated, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse

from codeturn.api.auth import require_operator_token
from codeturn.api.projections import (
    event_response,
    execution_plan_response,
    session_detail_response,
    session_response,
    turn_response,
)
from codeturn.api.schemas import (
    ApprovalDecisionRequest,
    CancelTurnRequest,
    CreateSessionRequest,
    EventResponse,
    ExecutionPlanResponse,
    ExpectedVersionRequest,
    RenameSessionRequest,
    SendMessageRequest,
    SendMessageResponse,
    SessionDetailResponse,
    SessionResponse,
    StartSessionRequest,
    StartSessionResponse,
    TurnResponse,
)
from codeturn.api.streaming import SessionEventStreamer
from codeturn.application.session_service import SessionService

router = APIRouter(
    prefix="/sessions",
    dependencies=[Depends(require_operator_token)],
)
IdempotencyHeader = Annotated[str | None, Header(alias="Idempotency-Key")]


@router.post("", status_code=201, response_model=SessionResponse)
async def create_session(
    body: CreateSessionRequest,
    request: Request,
    idempotency_key: IdempotencyHeader = None,
) -> JSONResponse:
    session = await _service(request).create_session(
        mode=body.mode.value,
        title=body.title,
        repository_ref=_repository_ref(body.repository_path),
        base_commit=body.base_commit,
        test_command=body.test_command,
        allowed_paths=body.allowed_paths,
        provider_profile=body.provider_profile,
        idempotency_key=_key(idempotency_key),
    )
    return JSONResponse(
        status_code=201,
        content=session_response(session).model_dump(mode="json"),
    )


@router.post("/start", status_code=201, response_model=StartSessionResponse)
async def start_session(
    body: StartSessionRequest,
    request: Request,
    idempotency_key: IdempotencyHeader = None,
) -> JSONResponse:
    result = await _service(request).start_session(
        title=body.title,
        repository_ref=_repository_ref(body.repository_path),
        test_command=body.test_command,
        initial_message=body.initial_message,
        provider_profile=body.provider_profile,
        idempotency_key=_key(idempotency_key),
    )
    response = StartSessionResponse(
        session=session_response(result.session),
        turn=turn_response(result.turn),
    )
    return JSONResponse(status_code=201, content=response.model_dump(mode="json"))


@router.get("", response_model=list[SessionResponse])
async def list_sessions(request: Request):
    sessions = await _service(request).list_sessions()
    return [session_response(session) for session in sessions]


@router.patch("/{session_id}", response_model=SessionResponse)
async def rename_session(
    session_id: UUID,
    body: RenameSessionRequest,
    request: Request,
    idempotency_key: IdempotencyHeader = None,
) -> JSONResponse:
    session = await _service(request).rename_session(
        session_id,
        title=body.title,
        expected_session_version=body.expected_session_version,
        idempotency_key=_key(idempotency_key),
    )
    return JSONResponse(
        status_code=200,
        content=session_response(session).model_dump(mode="json"),
    )


@router.get("/{session_id}", response_model=SessionDetailResponse)
async def get_session(session_id: UUID, request: Request):
    service = _service(request)
    session = await service.get_session(session_id)
    return session_detail_response(
        session,
        turns=await service.list_turns(session_id),
        messages=await service.list_messages(session_id),
    )


@router.get(
    "/{session_id}/turns/{turn_id}/plan",
    response_model=ExecutionPlanResponse,
)
async def get_execution_plan(
    session_id: UUID,
    turn_id: UUID,
    request: Request,
):
    plan = await _service(request).get_execution_plan(session_id, turn_id)
    return execution_plan_response(plan)


@router.post(
    "/{session_id}/messages",
    status_code=202,
    response_model=SendMessageResponse,
)
async def send_message(
    session_id: UUID,
    body: SendMessageRequest,
    request: Request,
    idempotency_key: IdempotencyHeader = None,
) -> JSONResponse:
    result = await _service(request).send_message(
        session_id,
        content=body.content,
        expected_session_version=body.expected_session_version,
        idempotency_key=_key(idempotency_key),
    )
    response = SendMessageResponse(
        session=session_response(result.session),
        turn=turn_response(result.turn),
    )
    return JSONResponse(status_code=202, content=response.model_dump(mode="json"))


@router.post("/{session_id}/archive", response_model=SessionResponse)
async def archive_session(
    session_id: UUID,
    body: ExpectedVersionRequest,
    request: Request,
    idempotency_key: IdempotencyHeader = None,
):
    session = await _service(request).set_archived(
        session_id,
        archived=True,
        expected_session_version=body.expected_session_version,
        idempotency_key=_key(idempotency_key),
    )
    return session_response(session)


@router.post("/{session_id}/unarchive", response_model=SessionResponse)
async def unarchive_session(
    session_id: UUID,
    body: ExpectedVersionRequest,
    request: Request,
    idempotency_key: IdempotencyHeader = None,
):
    session = await _service(request).set_archived(
        session_id,
        archived=False,
        expected_session_version=body.expected_session_version,
        idempotency_key=_key(idempotency_key),
    )
    return session_response(session)


@router.post(
    "/{session_id}/turns/{turn_id}/cancel",
    response_model=TurnResponse,
)
async def cancel_turn(
    session_id: UUID,
    turn_id: UUID,
    body: CancelTurnRequest,
    request: Request,
    idempotency_key: IdempotencyHeader = None,
):
    turn = await _service(request).cancel_turn(
        session_id,
        turn_id,
        expected_turn_version=body.expected_turn_version,
        reason=body.reason,
        idempotency_key=_key(idempotency_key),
    )
    return turn_response(turn)


@router.post(
    "/{session_id}/approvals/{approval_id}",
    status_code=202,
    response_model=TurnResponse,
)
async def decide_approval(
    session_id: UUID,
    approval_id: UUID,
    body: ApprovalDecisionRequest,
    request: Request,
    idempotency_key: IdempotencyHeader = None,
) -> JSONResponse:
    session = await _service(request).get_session(session_id)
    turn_id = session.active_turn_id
    if turn_id is None:
        raise ValueError("session has no active turn")
    turn = await _service(request).decide_approval(
        session_id,
        turn_id,
        approval_id,
        decision=body.decision,
        expected_turn_version=body.expected_turn_version,
        reason=body.reason,
        idempotency_key=_key(idempotency_key),
    )
    return JSONResponse(
        status_code=202,
        content=turn_response(turn).model_dump(mode="json"),
    )


@router.get("/{session_id}/events", response_model=list[EventResponse])
async def list_events(
    session_id: UUID,
    request: Request,
    after_sequence: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 500,
):
    events = await _service(request).list_events(
        session_id,
        after_sequence=after_sequence,
        limit=limit,
    )
    return [event_response(event) for event in events]


@router.get(
    "/{session_id}/events/stream",
    responses={
        200: {
            "content": {
                "text/event-stream": {
                    "schema": {"type": "string"},
                }
            }
        }
    },
)
async def stream_events(
    session_id: UUID,
    request: Request,
    after_sequence: Annotated[int, Query(ge=0)] = 0,
) -> StreamingResponse:
    service = _service(request)
    await service.get_session(session_id)
    return StreamingResponse(
        SessionEventStreamer(service).stream(
            session_id,
            after_sequence=after_sequence,
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


def _service(request: Request) -> SessionService:
    return cast(SessionService, request.app.state.session_service)


def _key(value: str | None) -> str:
    if value is None:
        raise ValueError("Idempotency-Key header is required")
    return value


def _repository_ref(repository_path: str | None) -> str | None:
    if repository_path is None:
        return None
    if (
        repository_path.startswith(("/", "\\"))
        or "\\" in repository_path
        or ":" in repository_path
        or "\x00" in repository_path
    ):
        raise ValueError("repository_path must be a relative POSIX path")
    path = PurePosixPath(repository_path)
    if not path.parts or any(part in {"", ".", ".."} for part in path.parts):
        raise ValueError("repository_path must be a relative POSIX path")
    return f"local:{path.as_posix()}"
