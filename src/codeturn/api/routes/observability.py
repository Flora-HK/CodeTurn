from datetime import UTC, datetime
from typing import cast
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict

from codeturn.api.auth import require_operator_token
from codeturn.api.projections import event_response
from codeturn.api.schemas import EventResponse
from codeturn.application.session_service import SessionService
from codeturn.domain.event import SessionEvent
from codeturn.observability import (
    EventMetrics,
    HttpMetricsSnapshot,
    project_event_metrics,
)

router = APIRouter(
    prefix="/observability",
    dependencies=[Depends(require_operator_token)],
)


class MetricsResponse(EventMetrics):
    model_config = ConfigDict(extra="forbid", frozen=True)

    generated_at: datetime
    http: HttpMetricsSnapshot


class TraceResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    trace_id: UUID
    events: tuple[EventResponse, ...]


@router.get("/metrics", response_model=MetricsResponse)
async def get_metrics(request: Request) -> MetricsResponse:
    service = cast(SessionService, request.app.state.session_service)
    events = await _all_events(service)
    event_metrics = project_event_metrics(events)
    return MetricsResponse(
        generated_at=datetime.now(UTC),
        http=request.app.state.http_metrics.snapshot(),
        **event_metrics.model_dump(),
    )


@router.get("/traces/{trace_id}", response_model=TraceResponse)
async def get_trace(trace_id: UUID, request: Request) -> TraceResponse:
    service = cast(SessionService, request.app.state.session_service)
    events = tuple(
        event_response(event)
        for event in await _all_events(service)
        if event.correlation_id == trace_id
    )
    return TraceResponse(trace_id=trace_id, events=events)


async def _all_events(service: SessionService) -> tuple[SessionEvent, ...]:
    events: list[SessionEvent] = []
    for session in await service.list_sessions():
        after_sequence = 0
        while True:
            batch = await service.list_events(
                session.id,
                after_sequence=after_sequence,
                limit=500,
            )
            events.extend(batch)
            if len(batch) < 500:
                break
            after_sequence = batch[-1].sequence
    return tuple(events)
