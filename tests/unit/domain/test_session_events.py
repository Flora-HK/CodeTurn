from datetime import UTC, datetime
from uuid import UUID

import pytest
from pydantic import ValidationError

from codeturn.domain.enums import EventType, MessageRole
from codeturn.domain.event import SessionEvent
from codeturn.domain.message import AssistantMessage, UserMessage

NOW = datetime(2026, 11, 29, 12, tzinfo=UTC)
SESSION_ID = UUID("10000000-0000-4000-8000-000000000001")
TURN_ID = UUID("20000000-0000-4000-8000-000000000001")
STEP_ID = UUID("25000000-0000-4000-8000-000000000001")
MESSAGE_ID = UUID("30000000-0000-4000-8000-000000000001")


def test_event_sequence_is_positive_and_turn_scope_is_optional() -> None:
    event = SessionEvent(
        event_id=UUID("50000000-0000-4000-8000-000000000001"),
        session_id=SESSION_ID,
        turn_id=None,
        step_id=None,
        sequence=1,
        type=EventType.SESSION_CREATED,
        schema_version="codeturn-v1",
        created_at=NOW,
        payload={"title": "Session"},
    )
    assert event.sequence == 1

    with pytest.raises(ValidationError):
        SessionEvent(
            event_id=UUID("50000000-0000-4000-8000-000000000002"),
            session_id=SESSION_ID,
            turn_id=TURN_ID,
            step_id=STEP_ID,
            sequence=0,
            type=EventType.MODEL_REQUESTED,
            schema_version="codeturn-v1",
            created_at=NOW,
            payload={},
        )


def test_user_and_assistant_messages_are_persistent_projections() -> None:
    user = UserMessage(
        message_id=MESSAGE_ID,
        session_id=SESSION_ID,
        turn_id=TURN_ID,
        content="Explain the runtime",
        event_sequence=2,
        created_at=NOW,
    )
    assistant = AssistantMessage(
        message_id=UUID("30000000-0000-4000-8000-000000000002"),
        session_id=SESSION_ID,
        turn_id=TURN_ID,
        content="It is session-first.",
        event_sequence=5,
        created_at=NOW,
    )

    assert user.role is MessageRole.USER
    assert assistant.role is MessageRole.ASSISTANT
