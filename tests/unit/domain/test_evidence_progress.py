from datetime import UTC, datetime
from uuid import UUID

from codeturn.domain.enums import EventType
from codeturn.domain.event import SessionEvent
from codeturn.domain.progress import assess_evidence_progress

NOW = datetime(2026, 12, 10, 10, tzinfo=UTC)
SESSION_ID = UUID(int=40_001)
TURN_ID = UUID(int=40_002)


def observation(
    sequence: int,
    *,
    step_id: UUID,
    tool_name: str = "read_file",
    structured_data: dict[str, object],
) -> SessionEvent:
    return SessionEvent(
        event_id=UUID(int=41_000 + sequence),
        session_id=SESSION_ID,
        turn_id=TURN_ID,
        step_id=step_id,
        sequence=sequence,
        type=EventType.OBSERVATION_RECORDED,
        created_at=NOW,
        payload={
            "tool_call_id": str(UUID(int=42_000 + sequence)),
            "tool_name": tool_name,
            "arguments_digest": "a" * 64,
            "observation": {
                "status": "SUCCEEDED",
                "summary": "tool completed",
                "structured_data": structured_data,
                "artifact_refs": [],
                "truncated": False,
                "duration_ms": 1,
                "error_code": None,
                "made_progress": False,
            },
        },
    )


def test_repeated_duplicate_evidence_reaches_progress_gate() -> None:
    duplicate = {
        "status": "DUPLICATE_REUSED",
        "existing_evidence_id": str(UUID(int=43_001)),
        "key_facts": ["reused read_file evidence"],
    }
    events = (
        observation(
            1,
            step_id=UUID(int=44_001),
            tool_name="read_file",
            structured_data={
                "path": "src/app.py",
                "start_line": 1,
                "end_line": 10,
                "content": "new",
            },
        ),
        observation(2, step_id=UUID(int=44_002), structured_data=duplicate),
        observation(3, step_id=UUID(int=44_003), structured_data=duplicate),
    )

    assessment = assess_evidence_progress(
        events,
        turn_id=TURN_ID,
        limit=2,
    )

    assert assessment.reached_gate
    assert assessment.no_novelty_streak == 2
    assert assessment.latest_novelty.is_empty


def test_workspace_write_contributes_new_evidence() -> None:
    events = (
        observation(
            1,
            step_id=UUID(int=44_001),
            structured_data={
                "path": "src/app.py",
                "start_line": 1,
                "end_line": 10,
                "content": "before",
            },
        ),
        observation(
            2,
            step_id=UUID(int=44_002),
            tool_name="apply_patch",
            structured_data={
                "changed_paths": ["src/app.py"],
                "patch_sha256": "b" * 64,
            },
        ),
    )

    assessment = assess_evidence_progress(
        events,
        turn_id=TURN_ID,
        limit=1,
    )

    assert not assessment.reached_gate
    assert assessment.latest_novelty.new_files == 1
