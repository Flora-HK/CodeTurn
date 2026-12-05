from datetime import UTC, datetime
from uuid import UUID

from codeturn.domain.enums import EventType
from codeturn.domain.event import SessionEvent
from codeturn.domain.tracing import trace_scope

TRACE_ID = UUID("11111111-1111-4111-8111-111111111111")


def test_event_uses_current_request_trace_id() -> None:
    with trace_scope(TRACE_ID):
        event = SessionEvent(
            event_id=UUID(int=1),
            session_id=UUID(int=2),
            sequence=1,
            type=EventType.SESSION_CREATED,
            created_at=datetime(2026, 12, 5, tzinfo=UTC),
        )

    assert event.correlation_id == TRACE_ID


def test_event_has_no_trace_outside_scope() -> None:
    event = SessionEvent(
        event_id=UUID(int=3),
        session_id=UUID(int=4),
        sequence=1,
        type=EventType.SESSION_CREATED,
        created_at=datetime(2026, 12, 5, tzinfo=UTC),
    )

    assert event.correlation_id is None
