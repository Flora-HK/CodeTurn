from datetime import UTC, datetime
from uuid import UUID

from pydantic import TypeAdapter

from repairpilot.domain.enums import EventType
from repairpilot.domain.events import (
    AgentEvent,
    ApprovalRequestedEvent,
    ApprovalRequestedPayload,
    EventAdapter,
)


def test_event_union_covers_every_declared_event_type() -> None:
    adapter = TypeAdapter(AgentEvent)
    schema = adapter.json_schema()
    mapping = schema["discriminator"]["mapping"]
    assert set(mapping) == {event.value for event in EventType}


def test_tool_finished_event_accepts_observation() -> None:
    from repairpilot.domain.enums import ToolCallStatus
    from repairpilot.domain.events import ToolFinishedEvent, ToolFinishedPayload
    from repairpilot.domain.tooling import Observation

    event = ToolFinishedEvent(
        event_id=UUID("00000000-0000-4000-8000-000000000030"),
        run_id=UUID("00000000-0000-4000-8000-000000000031"),
        sequence=3,
        created_at=datetime(2026, 11, 27, tzinfo=UTC),
        payload=ToolFinishedPayload(
            tool_call_id=UUID("00000000-0000-4000-8000-000000000032"),
            tool_name="run_tests",
            duration_ms=20,
            observation=Observation(
                status=ToolCallStatus.SUCCEEDED,
                summary="1 test passed",
            ),
        ),
    )
    assert event.type == "TOOL_FINISHED"


def test_approval_requested_event_carries_request_id_and_safe_preview() -> None:
    event = ApprovalRequestedEvent(
        event_id=UUID("00000000-0000-4000-8000-000000000033"),
        run_id=UUID("00000000-0000-4000-8000-000000000034"),
        sequence=4,
        created_at=datetime(2026, 11, 27, tzinfo=UTC),
        payload=ApprovalRequestedPayload(
            approval_request_id=UUID("00000000-0000-4000-8000-000000000035"),
            tool_call_id=UUID("00000000-0000-4000-8000-000000000036"),
            tool_name="run_tests",
            arguments_digest="4" * 64,
            arguments_preview={"targets": ["tests/test_value.py"], "timeout_seconds": 300},
            reason="run bounded tests",
        ),
    )

    restored = EventAdapter.validate_json(event.model_dump_json())

    assert isinstance(restored, ApprovalRequestedEvent)
    assert restored.payload.approval_request_id == UUID("00000000-0000-4000-8000-000000000035")
    assert restored.payload.arguments_preview == {
        "targets": ["tests/test_value.py"],
        "timeout_seconds": 300,
    }
