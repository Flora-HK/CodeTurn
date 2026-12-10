from datetime import UTC, datetime
from uuid import UUID

from codeturn.domain.context_ledger import (
    Coverage,
    EvidenceLedger,
    WorkingState,
)
from codeturn.domain.enums import EventType
from codeturn.domain.event import SessionEvent

NOW = datetime(2026, 12, 9, 10, tzinfo=UTC)
SESSION_ID = UUID(int=7001)
OLD_TURN_ID = UUID(int=7002)
CURRENT_TURN_ID = UUID(int=7003)


def event(
    sequence: int,
    event_type: EventType,
    *,
    turn_id: UUID = OLD_TURN_ID,
    step_id: UUID | None = None,
    payload: dict[str, object] | None = None,
) -> SessionEvent:
    return SessionEvent(
        event_id=UUID(int=8000 + sequence),
        session_id=SESSION_ID,
        turn_id=turn_id,
        step_id=step_id,
        sequence=sequence,
        type=event_type,
        created_at=NOW,
        payload=payload or {},
    )


def decision(
    sequence: int,
    *,
    tool_call_id: UUID,
    tool_name: str,
    arguments: dict[str, object],
    step_id: UUID,
) -> SessionEvent:
    return event(
        sequence,
        EventType.DECISION_RECORDED,
        step_id=step_id,
        payload={
            "decision_type": "CALL_TOOL",
            "tool_call_id": str(tool_call_id),
            "provider_call_id": f"call-{tool_call_id.int}",
            "tool_name": tool_name,
            "arguments": arguments,
            "arguments_digest": f"{tool_call_id.int:064x}"[-64:],
        },
    )


def observation(
    sequence: int,
    *,
    tool_call_id: UUID,
    tool_name: str,
    step_id: UUID,
    structured_data: dict[str, object],
    artifact_refs: tuple[UUID, ...] = (),
    status: str = "SUCCEEDED",
    summary: str = "tool completed",
) -> SessionEvent:
    return event(
        sequence,
        EventType.OBSERVATION_RECORDED,
        step_id=step_id,
        payload={
            "tool_call_id": str(tool_call_id),
            "tool_name": tool_name,
            "arguments_digest": f"{tool_call_id.int:064x}"[-64:],
            "observation": {
                "status": status,
                "summary": summary,
                "structured_data": structured_data,
                "artifact_refs": [str(value) for value in artifact_refs],
                "truncated": False,
                "duration_ms": 1,
                "error_code": None,
                "made_progress": True,
            },
        },
    )


def test_working_state_uses_event_facts_not_assistant_questions() -> None:
    events = (
        event(
            1,
            EventType.USER_MESSAGE_RECORDED,
            payload={"content": "Build the parser safely."},
        ),
        event(
            2,
            EventType.ASSISTANT_MESSAGE_RECORDED,
            payload={"content": "Should I delete the migration?"},
        ),
        event(
            3,
            EventType.APPROVAL_GRANTED,
            payload={"tool_call_id": str(UUID(int=9001))},
        ),
        event(
            4,
            EventType.USER_MESSAGE_RECORDED,
            turn_id=CURRENT_TURN_ID,
            payload={"content": "Fix only parser.py and preserve the API."},
        ),
        observation(
            5,
            tool_call_id=UUID(int=9002),
            tool_name="run_tests",
            step_id=UUID(int=9003),
            structured_data={
                "command": ["pytest", "tests/test_parser.py"],
                "exit_code": 1,
                "tests_failed": 1,
            },
            status="SUCCEEDED",
            summary="tests failed",
        ),
    )

    state = WorkingState.from_events(events, turn_id=CURRENT_TURN_ID)

    assert state.original_goal == "Build the parser safely."
    assert state.current_request == "Fix only parser.py and preserve the API."
    assert state.confirmed_decisions
    assert state.last_test_status.value == "FAILED"
    assert not any("delete the migration" in gap for gap in state.open_gaps)


def test_evidence_ledger_extracts_structured_facts_and_coverage() -> None:
    tools = (
        (
            "read_file",
            {"path": "src/parser.py", "start_line": 10, "end_line": 25},
            {"path": "src/parser.py", "start_line": 10, "end_line": 25, "content": "x"},
        ),
        (
            "search_code",
            {"query": "repairpilot", "path": ".", "glob": "**/*.py"},
            {"matches": [{"path": "src/parser.py", "line": 12, "preview": "repairpilot"}]},
        ),
        ("glob", {"pattern": "src/**/*.py"}, {"paths": ["src/parser.py"]}),
        (
            "repository_overview",
            {"max_entries": 20},
            {
                "top_level": ["src", "tests", "pyproject.toml"],
                "entry_files": ["pyproject.toml"],
                "file_types": {"Python": 2},
                "total_files": 2,
            },
        ),
        (
            "run_tests",
            {"targets": ["tests/test_parser.py"]},
            {
                "command": ["pytest", "tests/test_parser.py"],
                "exit_code": 1,
                "tests_passed": 2,
                "tests_failed": 1,
            },
        ),
        (
            "apply_patch",
            {"unified_diff": "diff --git a/src/parser.py b/src/parser.py"},
            {"changed_paths": ["src/parser.py"], "patch_sha256": "a" * 64},
        ),
        (
            "git_diff",
            {"paths": ["src/parser.py"]},
            {"changed_files": 1, "diff": "diff --git a/src/parser.py b/src/parser.py"},
        ),
    )
    events: list[SessionEvent] = [
        event(
            1,
            EventType.USER_MESSAGE_RECORDED,
            payload={"content": "Inspect and fix parser.py"},
        )
    ]
    sequence = 2
    for index, (tool_name, arguments, data) in enumerate(tools):
        tool_call_id = UUID(int=10_000 + index)
        step_id = UUID(int=11_000 + index)
        events.extend(
            (
                decision(
                    sequence,
                    tool_call_id=tool_call_id,
                    tool_name=tool_name,
                    arguments=arguments,
                    step_id=step_id,
                ),
                observation(
                    sequence + 1,
                    tool_call_id=tool_call_id,
                    tool_name=tool_name,
                    step_id=step_id,
                    structured_data=data,
                    artifact_refs=(UUID(int=12_000 + index),),
                ),
            )
        )
        sequence += 2

    ledger = EvidenceLedger.from_events(tuple(events))
    coverage = Coverage.from_ledger(ledger)

    assert len(ledger.records) == len(tools)
    assert {record.tool_name for record in ledger.records} == {item[0] for item in tools}
    assert any(
        ref.path == "src/parser.py" and ref.start_line == 10
        for item in ledger.records
        for ref in item.file_refs
    )
    assert any("repairpilot" in fact for item in ledger.records for fact in item.key_facts)
    assert "**/*.py" in coverage.patterns
    targets = {target for run in coverage.test_runs for target in run.targets}
    assert "tests/test_parser.py" in targets
    assert "src/parser.py" in coverage.modified_files
    assert ledger.workspace_generation == 1
