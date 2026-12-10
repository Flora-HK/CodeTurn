from datetime import UTC, datetime
from uuid import UUID

from codeturn.domain.enums import EventType
from codeturn.domain.event import SessionEvent
from codeturn.runtime.tool_intent import find_reusable_evidence

NOW = datetime(2026, 12, 10, 10, tzinfo=UTC)
SESSION_ID = UUID(int=30_001)
TURN_ID = UUID(int=30_002)


def events_for_tool(
    *,
    tool_name: str,
    arguments: dict[str, object],
    structured_data: dict[str, object],
    truncated: bool = False,
) -> tuple[SessionEvent, ...]:
    tool_call_id = UUID(int=31_001)
    step_id = UUID(int=31_002)
    decision = SessionEvent(
        event_id=UUID(int=32_001),
        session_id=SESSION_ID,
        turn_id=TURN_ID,
        step_id=step_id,
        sequence=1,
        type=EventType.DECISION_RECORDED,
        created_at=NOW,
        payload={
            "decision_type": "CALL_TOOL",
            "tool_call_id": str(tool_call_id),
            "provider_call_id": "call-1",
            "tool_name": tool_name,
            "arguments": arguments,
            "arguments_digest": "a" * 64,
        },
    )
    observation = SessionEvent(
        event_id=UUID(int=32_002),
        session_id=SESSION_ID,
        turn_id=TURN_ID,
        step_id=step_id,
        sequence=2,
        type=EventType.OBSERVATION_RECORDED,
        created_at=NOW,
        payload={
            "tool_call_id": str(tool_call_id),
            "tool_name": tool_name,
            "arguments_digest": "a" * 64,
            "observation": {
                "status": "SUCCEEDED",
                "summary": "tool completed",
                "structured_data": structured_data,
                "artifact_refs": [],
                "truncated": truncated,
                "duration_ms": 1,
                "error_code": None,
                "made_progress": True,
            },
        },
    )
    return decision, observation


def test_same_search_reuses_evidence_when_result_was_not_truncated() -> None:
    events = events_for_tool(
        tool_name="search_code",
        arguments={
            "query": "repairpilot",
            "path": ".",
            "glob": "**/*.py",
            "max_results": 100,
        },
        structured_data={
            "matches": [{"path": "src/app.py", "line": 10, "preview": "repairpilot"}]
        },
    )

    reusable = find_reusable_evidence(
        events,
        tool_name="search_code",
        arguments={
            "query": "repairpilot",
            "path": ".",
            "glob": "**/*.py",
            "max_results": 200,
        },
        workspace_generation=0,
    )

    assert reusable is not None
    assert reusable.tool_name == "search_code"
    assert reusable.summary


def test_truncated_search_allows_expanded_result_limit() -> None:
    events = events_for_tool(
        tool_name="search_code",
        arguments={
            "query": "repairpilot",
            "path": ".",
            "glob": "**/*.py",
            "max_results": 100,
        },
        structured_data={"matches": []},
        truncated=True,
    )

    reusable = find_reusable_evidence(
        events,
        tool_name="search_code",
        arguments={
            "query": "repairpilot",
            "path": ".",
            "glob": "**/*.py",
            "max_results": 200,
        },
        workspace_generation=0,
    )

    assert reusable is None


def test_read_range_is_reused_only_when_already_covered() -> None:
    events = events_for_tool(
        tool_name="read_file",
        arguments={"path": "src/app.py", "start_line": 1, "end_line": 20},
        structured_data={
            "path": "src/app.py",
            "start_line": 1,
            "end_line": 20,
            "content": "content",
        },
        truncated=True,
    )

    covered = find_reusable_evidence(
        events,
        tool_name="read_file",
        arguments={"path": "src/app.py", "start_line": 10, "end_line": 15},
        workspace_generation=0,
    )
    uncovered = find_reusable_evidence(
        events,
        tool_name="read_file",
        arguments={"path": "src/app.py", "start_line": 21, "end_line": 30},
        workspace_generation=0,
    )

    assert covered is not None
    assert uncovered is None


def test_workspace_change_invalidates_previous_read_evidence() -> None:
    events = events_for_tool(
        tool_name="read_file",
        arguments={"path": "src/app.py", "start_line": 1, "end_line": 20},
        structured_data={
            "path": "src/app.py",
            "start_line": 1,
            "end_line": 20,
            "content": "before",
        },
    )

    reusable = find_reusable_evidence(
        events,
        tool_name="read_file",
        arguments={"path": "src/app.py", "start_line": 10, "end_line": 15},
        workspace_generation=1,
    )

    assert reusable is None
