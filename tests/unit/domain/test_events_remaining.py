from datetime import UTC, datetime
from uuid import UUID

from pydantic import TypeAdapter

from repairpilot.domain.enums import EventType
from repairpilot.domain.events import AgentEvent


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
