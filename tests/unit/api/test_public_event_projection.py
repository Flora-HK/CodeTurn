from datetime import UTC, datetime
from uuid import UUID

from codeturn.api.projections import event_response
from codeturn.domain.enums import EventType
from codeturn.domain.event import SessionEvent


def event(
    event_type: EventType,
    payload: dict,
) -> SessionEvent:
    return SessionEvent(
        event_id=UUID(int=1),
        session_id=UUID(int=2),
        turn_id=UUID(int=3),
        step_id=UUID(int=4),
        sequence=1,
        type=event_type,
        created_at=datetime(2026, 12, 5, 10, tzinfo=UTC),
        payload=payload,
    )


def test_event_projection_redacts_model_text_arguments_and_tool_output() -> None:
    assistant = event_response(
        event(
            EventType.ASSISTANT_MESSAGE_RECORDED,
            {"message_id": str(UUID(int=10)), "content": "private model response"},
        )
    )
    decision = event_response(
        event(
            EventType.DECISION_RECORDED,
            {
                "decision_type": "CALL_TOOL",
                "tool_name": "read_file",
                "arguments_digest": "a" * 64,
                "arguments": {"path": "private.txt"},
                "arguments_preview": {"path": "private.txt"},
            },
        )
    )
    observation = event_response(
        event(
            EventType.OBSERVATION_RECORDED,
            {
                "tool_call_id": str(UUID(int=11)),
                "tool_name": "read_file",
                "arguments_digest": "a" * 64,
                "observation": {
                    "status": "SUCCEEDED",
                    "summary": "private file content",
                    "structured_data": {"content": "secret"},
                    "artifact_refs": [str(UUID(int=12))],
                    "truncated": False,
                    "duration_ms": 10,
                    "error_code": None,
                    "made_progress": True,
                },
            },
        )
    )

    assert "content" not in assistant.payload
    assert "arguments" not in decision.payload
    assert decision.payload["arguments_preview"] == {"path": "private.txt"}
    assert "summary" not in observation.payload["observation"]
    assert "structured_data" not in observation.payload["observation"]
    assert observation.payload["observation"]["artifact_refs"] == [str(UUID(int=12))]
