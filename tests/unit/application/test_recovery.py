from datetime import UTC, datetime
from uuid import UUID

from codeturn.application.session_service import (
    _model_result_is_uncertain,
    _tool_result_is_uncertain,
)
from codeturn.domain.enums import EventType
from codeturn.domain.event import SessionEvent

NOW = datetime(2026, 11, 29, 12, tzinfo=UTC)
SESSION_ID = UUID(int=80_001)
TURN_ID = UUID(int=80_002)
TOOL_CALL_ID = UUID(int=80_003)


def event(sequence: int, event_type: EventType, payload: dict | None = None) -> SessionEvent:
    return SessionEvent(
        event_id=UUID(int=90_000 + sequence),
        session_id=SESSION_ID,
        turn_id=TURN_ID,
        sequence=sequence,
        type=event_type,
        created_at=NOW,
        payload=payload or {},
    )


def test_tool_started_without_terminal_observation_is_uncertain() -> None:
    events = (
        event(1, EventType.TOOL_STARTED, {"tool_call_id": str(TOOL_CALL_ID)}),
    )
    assert _tool_result_is_uncertain(events, TURN_ID)


def test_tool_with_terminal_observation_is_not_retried_as_uncertain() -> None:
    events = (
        event(1, EventType.TOOL_STARTED, {"tool_call_id": str(TOOL_CALL_ID)}),
        event(2, EventType.TOOL_FINISHED, {"tool_call_id": str(TOOL_CALL_ID)}),
    )
    assert not _tool_result_is_uncertain(events, TURN_ID)


def test_model_request_without_response_is_uncertain() -> None:
    events = (
        event(1, EventType.MODEL_REQUESTED),
        event(2, EventType.MODEL_RESPONDED),
        event(3, EventType.MODEL_REQUESTED),
    )
    assert _model_result_is_uncertain(events, TURN_ID)
