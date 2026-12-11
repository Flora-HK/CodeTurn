from datetime import UTC, datetime
from uuid import UUID

from codeturn.domain.enums import EventType
from codeturn.domain.event import SessionEvent
from codeturn.domain.model import ProviderCapabilities
from codeturn.domain.session import create_chat_session
from codeturn.runtime.context_assembler import ContextAssembler

NOW = datetime(2026, 12, 10, 14, tzinfo=UTC)
SESSION_ID = UUID(int=92_001)
TURN_ID = UUID(int=92_002)
STEP_ID = UUID(int=92_003)
TOOL_CALL_ID = UUID(int=92_004)


def events(*, model_view: dict[str, object] | None) -> tuple[SessionEvent, ...]:
    observation = {
        "status": "SUCCEEDED",
        "summary": "read README",
        "structured_data": {
            "path": "README.md",
            "start_line": 1,
            "end_line": 2,
            "content": "# CodeTurn\nRepository guide.",
        },
        "artifact_refs": [],
        "truncated": False,
        "duration_ms": 1,
        "error_code": None,
        "made_progress": True,
    }
    if model_view is not None:
        observation["model_view"] = model_view
    return (
        SessionEvent(
            event_id=UUID(int=93_001),
            session_id=SESSION_ID,
            turn_id=TURN_ID,
            sequence=1,
            type=EventType.USER_MESSAGE_RECORDED,
            created_at=NOW,
            payload={"content": "What does the README say?"},
        ),
        SessionEvent(
            event_id=UUID(int=93_002),
            session_id=SESSION_ID,
            turn_id=TURN_ID,
            step_id=STEP_ID,
            sequence=2,
            type=EventType.DECISION_RECORDED,
            created_at=NOW,
            payload={
                "decision_type": "CALL_TOOL",
                "tool_call_id": str(TOOL_CALL_ID),
                "provider_call_id": "call-readme",
                "tool_name": "read_file",
                "arguments": {"path": "README.md"},
                "arguments_digest": "a" * 64,
            },
        ),
        SessionEvent(
            event_id=UUID(int=93_003),
            session_id=SESSION_ID,
            turn_id=TURN_ID,
            step_id=STEP_ID,
            sequence=3,
            type=EventType.OBSERVATION_RECORDED,
            created_at=NOW,
            payload={
                "tool_call_id": str(TOOL_CALL_ID),
                "tool_name": "read_file",
                "arguments_digest": "a" * 64,
                "observation": observation,
            },
        ),
    )


def test_persisted_model_view_is_sent_to_next_model_request() -> None:
    session = create_chat_session(
        session_id=SESSION_ID,
        title="README content",
        created_at=NOW,
    )
    assembly = ContextAssembler().build(
        session,
        events(
            model_view={
                "path": "README.md",
                "start_line": 1,
                "end_line": 2,
                "content": "# CodeTurn\nRepository guide.",
                "truncated": False,
            }
        ),
        (),
        turn_id=TURN_ID,
        capabilities=ProviderCapabilities(),
        max_output_tokens=1_000,
    )

    tool_message = next(
        message for message in assembly.request.messages if message.role.value == "tool"
    )
    assert "# CodeTurn" in (tool_message.content or "")
    assert "Repository guide." in (tool_message.content or "")


def test_legacy_observation_falls_back_to_bounded_file_content() -> None:
    session = create_chat_session(
        session_id=SESSION_ID,
        title="Legacy README content",
        created_at=NOW,
    )
    assembly = ContextAssembler().build(
        session,
        events(model_view=None),
        (),
        turn_id=TURN_ID,
        capabilities=ProviderCapabilities(),
        max_output_tokens=1_000,
    )

    tool_message = next(
        message for message in assembly.request.messages if message.role.value == "tool"
    )
    assert "# CodeTurn" in (tool_message.content or "")
