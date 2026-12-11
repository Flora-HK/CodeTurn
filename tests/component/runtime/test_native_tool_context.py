from datetime import UTC, datetime
from uuid import UUID

from codeturn.domain.context import ContextSummary
from codeturn.domain.context_ledger import AnchorKind, StateAnchor
from codeturn.domain.enums import EventType, TestStatus, ToolCallStatus
from codeturn.domain.event import SessionEvent
from codeturn.domain.message import UserMessage
from codeturn.domain.session import create_chat_session
from codeturn.domain.tooling import Observation, ToolEvidence
from codeturn.runtime.context_pipeline import ContextPipeline
from codeturn.runtime.tools.registry import DEFAULT_TOOL_DEFINITIONS

NOW = datetime(2026, 12, 9, 9, tzinfo=UTC)


def test_tool_evidence_is_reconstructed_as_paired_native_messages() -> None:
    session = create_chat_session(
        session_id=UUID(int=2101),
        title="Native tools",
        created_at=NOW,
    )
    step_id = UUID(int=2102)
    evidence = (
        ToolEvidence(
            tool_call_id=UUID(int=2103),
            provider_call_id="call-1",
            step_id=step_id,
            tool_name="list_files",
            arguments_digest="a" * 64,
            observation=Observation(
                status=ToolCallStatus.SUCCEEDED,
                summary="listed 2 files",
                structured_data={"entries": [{"path": "README.md", "size_bytes": 10}]},
            ),
            recorded_at=NOW,
        ),
        ToolEvidence(
            tool_call_id=UUID(int=2104),
            provider_call_id="call-2",
            step_id=step_id,
            tool_name="read_file",
            arguments_digest="b" * 64,
            observation=Observation(
                status=ToolCallStatus.SUCCEEDED,
                summary="read README.md",
                structured_data={"content": "# Demo"},
            ),
            recorded_at=NOW,
        ),
    )

    request = ContextPipeline().build(
        session,
        (
            UserMessage(
                message_id=UUID(int=2105),
                session_id=session.id,
                turn_id=UUID(int=2106),
                content="Explain the repository",
                event_sequence=1,
                created_at=NOW,
            ),
        ),
        evidence,
        DEFAULT_TOOL_DEFINITIONS,
        max_output_tokens=1000,
    )

    assistant = next(
        message
        for message in request.messages
        if message.role.value == "assistant" and message.tool_calls
    )
    tool_messages = [
        message for message in request.messages if message.role.value == "tool"
    ]
    assert [
        call.provider_call_id for call in assistant.tool_calls
    ] == ["call-1", "call-2"]
    assert [message.tool_call_id for message in tool_messages] == ["call-1", "call-2"]
    assert {tool.name for tool in request.tools} == {
        definition.name for definition in DEFAULT_TOOL_DEFINITIONS
    }
    assert all(tool.parameters["additionalProperties"] is False for tool in request.tools)


def test_context_is_rebuilt_in_event_order_across_turns() -> None:
    session = create_chat_session(
        session_id=UUID(int=2201),
        title="Event order",
        created_at=NOW,
    )
    turn_id = UUID(int=2202)
    step_id = UUID(int=2203)
    tool_call_id = UUID(int=2204)
    events = (
        _event(
            1,
            EventType.USER_MESSAGE_RECORDED,
            session.id,
            turn_id,
            {"content": "First request", "message_id": str(UUID(int=2205))},
        ),
        _event(
            2,
            EventType.DECISION_RECORDED,
            session.id,
            turn_id,
            {
                "decision_type": "CALL_TOOL",
                "tool_call_id": str(tool_call_id),
                "provider_call_id": "call-1",
                "tool_name": "list_files",
                "arguments": {"path": "."},
                "arguments_digest": "a" * 64,
            },
            step_id=step_id,
        ),
        _event(
            3,
            EventType.OBSERVATION_RECORDED,
            session.id,
            turn_id,
            {
                "tool_call_id": str(tool_call_id),
                "tool_name": "list_files",
                "arguments_digest": "a" * 64,
                "observation": {
                    "status": "SUCCEEDED",
                    "summary": "listed files",
                    "structured_data": {"entries": []},
                },
            },
            step_id=step_id,
        ),
        _event(
            4,
            EventType.ASSISTANT_MESSAGE_RECORDED,
            session.id,
            turn_id,
            {"content": "First answer", "message_id": str(UUID(int=2206))},
            step_id=step_id,
        ),
        _event(
            5,
            EventType.USER_MESSAGE_RECORDED,
            session.id,
            UUID(int=2207),
            {"content": "Second request", "message_id": str(UUID(int=2208))},
        ),
    )

    request = ContextPipeline().build_from_events(
        session,
        events,
        DEFAULT_TOOL_DEFINITIONS,
        max_output_tokens=1000,
    )

    roles = [(message.role.value, bool(message.tool_calls)) for message in request.messages]
    assert roles == [
        ("system", False),
        ("user", False),
        ("assistant", True),
        ("tool", False),
        ("assistant", False),
        ("user", False),
    ]


def test_compacted_context_excludes_events_covered_by_summary() -> None:
    session = create_chat_session(
        session_id=UUID(int=2301),
        title="Compacted events",
        created_at=NOW,
    )
    turn_id = UUID(int=2302)
    step_id = UUID(int=2303)
    tool_call_id = UUID(int=2304)
    events = (
        _event(
            1,
            EventType.USER_MESSAGE_RECORDED,
            session.id,
            turn_id,
            {"content": "Old request", "message_id": str(UUID(int=2305))},
        ),
        _event(
            2,
            EventType.DECISION_RECORDED,
            session.id,
            turn_id,
            {
                "decision_type": "CALL_TOOL",
                "tool_call_id": str(tool_call_id),
                "provider_call_id": "old-call",
                "tool_name": "read_file",
                "arguments": {"path": "old.py"},
                "arguments_digest": "a" * 64,
            },
            step_id=step_id,
        ),
        _event(
            3,
            EventType.OBSERVATION_RECORDED,
            session.id,
            turn_id,
            {
                "tool_call_id": str(tool_call_id),
                "tool_name": "read_file",
                "arguments_digest": "a" * 64,
                "observation": {
                    "status": "SUCCEEDED",
                    "summary": "old result",
                    "structured_data": {},
                },
            },
            step_id=step_id,
        ),
        _event(
            4,
            EventType.USER_MESSAGE_RECORDED,
            session.id,
            UUID(int=2306),
            {"content": "Current request", "message_id": str(UUID(int=2307))},
        ),
    )
    summary = ContextSummary(
        session_goal=StateAnchor(
            kind=AnchorKind.GOAL,
            text="Old request",
            source_event_ids=(UUID(int=2301),),
        ),
        current_objective=StateAnchor(
            kind=AnchorKind.REQUEST,
            text="Current request",
            source_event_ids=(UUID(int=2302),),
        ),
        confirmed_decisions=(),
        constraints=(),
        repository_facts=(),
        modified_files=(),
        last_test_status=TestStatus.UNKNOWN,
        failed_attempts=(),
        open_gaps=(),
        next_actions=(),
        semantic_notes=(),
        covered_event_segments=((1, 3),),
        source_event_range=(1, 3),
        workspace_generation=0,
        manifest_hash="0" * 64,
        created_at=NOW,
    )

    request = ContextPipeline().build_from_events(
        session,
        events,
        DEFAULT_TOOL_DEFINITIONS,
        summary=summary,
        max_output_tokens=1000,
    )

    assert any(
        message.role.value == "user" and message.content == "Current request"
        for message in request.messages
    )
    assert not any(message.role.value == "tool" for message in request.messages)


def _event(
    sequence: int,
    event_type: EventType,
    session_id: UUID,
    turn_id: UUID,
    payload: dict,
    *,
    step_id: UUID | None = None,
) -> SessionEvent:
    return SessionEvent(
        event_id=UUID(int=5000 + sequence),
        session_id=session_id,
        turn_id=turn_id,
        step_id=step_id,
        sequence=sequence,
        type=event_type,
        created_at=NOW,
        payload=payload,
    )
