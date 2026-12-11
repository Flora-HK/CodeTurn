from datetime import UTC, datetime
from uuid import UUID

import pytest

from codeturn.domain.context_plan import ContextSelectionReason
from codeturn.domain.enums import EventType
from codeturn.domain.event import SessionEvent
from codeturn.domain.model import ModelRequest, ProviderCapabilities
from codeturn.domain.session import create_chat_session
from codeturn.runtime.context_assembler import ContextAssembler, ContextAssemblyError

NOW = datetime(2026, 12, 9, 10, tzinfo=UTC)
SESSION_ID = UUID(int=20_001)
TURN_ID = UUID(int=20_002)


def event(
    sequence: int,
    event_type: EventType,
    *,
    turn_id: UUID = TURN_ID,
    step_id: UUID | None = None,
    payload: dict[str, object] | None = None,
) -> SessionEvent:
    return SessionEvent(
        event_id=UUID(int=21_000 + sequence),
        session_id=SESSION_ID,
        turn_id=turn_id,
        step_id=step_id,
        sequence=sequence,
        type=event_type,
        created_at=NOW,
        payload=payload or {},
    )


def tool_batch(
    sequence: int,
    *,
    step: int,
    tool_call_id: UUID,
    provider_call_id: str,
    content: str,
) -> tuple[SessionEvent, ...]:
    step_id = UUID(int=22_000 + step)
    return (
        event(
            sequence,
            EventType.DECISION_RECORDED,
            step_id=step_id,
            payload={
                "decision_type": "CALL_TOOL",
                "tool_call_id": str(tool_call_id),
                "provider_call_id": provider_call_id,
                "tool_name": "read_file",
                "arguments": {"path": f"src/file_{step}.py"},
                "arguments_digest": f"{step:064d}",
            },
        ),
        event(
            sequence + 1,
            EventType.OBSERVATION_RECORDED,
            step_id=step_id,
            payload={
                "tool_call_id": str(tool_call_id),
                "tool_name": "read_file",
                "arguments_digest": f"{step:064d}",
                "observation": {
                    "status": "SUCCEEDED",
                    "summary": f"read file {step}",
                    "structured_data": {
                        "path": f"src/file_{step}.py",
                        "start_line": 1,
                        "end_line": 10,
                        "content": content,
                    },
                    "artifact_refs": [],
                    "truncated": False,
                    "duration_ms": 1,
                    "error_code": None,
                    "made_progress": True,
                },
            },
        ),
    )


def events() -> tuple[SessionEvent, ...]:
    return (
        event(
            1,
            EventType.USER_MESSAGE_RECORDED,
            payload={"content": "Inspect parser behavior"},
        ),
        *tool_batch(
            2,
            step=1,
            tool_call_id=UUID(int=23_001),
            provider_call_id="call-1",
            content="old" * 500,
        ),
        *tool_batch(
            4,
            step=2,
            tool_call_id=UUID(int=23_002),
            provider_call_id="call-2",
            content="middle" * 500,
        ),
        *tool_batch(
            6,
            step=3,
            tool_call_id=UUID(int=23_003),
            provider_call_id="call-3",
            content="latest" * 500,
        ),
        event(
            8,
            EventType.USER_MESSAGE_RECORDED,
            payload={"content": "Explain the parser without another tool call"},
        ),
    )


def test_assembler_preserves_current_request_and_complete_tool_pairs() -> None:
    session = create_chat_session(
        session_id=SESSION_ID,
        title="Assembler",
        created_at=NOW,
    )
    capabilities = ProviderCapabilities(
        context_window_tokens=4_000,
        max_output_tokens=400,
        safety_margin_tokens=100,
    )

    assembly = ContextAssembler().build(
        session,
        events(),
        (),
        turn_id=TURN_ID,
        capabilities=capabilities,
        max_output_tokens=400,
        token_budget=1_800,
    )

    assert assembly.request.messages[-1].role.value == "user"
    assert assembly.request.messages[-1].content == "Explain the parser without another tool call"
    pairs = []
    for index, message in enumerate(assembly.request.messages):
        if message.role.value == "assistant" and message.tool_calls:
            expected = {call.provider_call_id for call in message.tool_calls}
            following = assembly.request.messages[
                index + 1 : index + 1 + len(expected)
            ]
            pairs.append(
                len(following) == len(expected)
                and all(result.role.value == "tool" for result in following)
                and {result.tool_call_id for result in following} == expected
            )
    assert pairs
    assert all(pairs)
    assert assembly.manifest.current_request_preserved
    assert assembly.manifest.tool_pairs_preserved
    assert assembly.manifest.estimated_request_tokens <= 1_800
    assert assembly.manifest.selected_evidence_ids
    assert ContextSelectionReason.PROTECTED in {
        item.reason for item in assembly.manifest.selected_candidates
    }
    assert assembly.manifest.omitted_candidates


def test_assembler_fails_when_pinned_request_cannot_fit() -> None:
    session = create_chat_session(
        session_id=SESSION_ID,
        title="Assembler failure",
        created_at=NOW,
    )
    events_with_huge_request = (
        *events()[:-1],
        event(
            8,
            EventType.USER_MESSAGE_RECORDED,
            payload={"content": "x" * 20_000},
        ),
    )
    capabilities = ProviderCapabilities(
        context_window_tokens=4_000,
        max_output_tokens=400,
        safety_margin_tokens=100,
    )

    with pytest.raises(ContextAssemblyError, match="current request"):
        ContextAssembler().build(
            session,
            events_with_huge_request,
            (),
            turn_id=TURN_ID,
            capabilities=capabilities,
            max_output_tokens=400,
        )


def test_assembler_expands_target_up_to_usable_window_for_pinned_request() -> None:
    session = create_chat_session(
        session_id=SESSION_ID,
        title="Large pinned request",
        created_at=NOW,
    )
    request_content = "x" * 60_000
    events_with_large_request = (
        event(
            1,
            EventType.USER_MESSAGE_RECORDED,
            payload={"content": request_content},
        ),
    )
    capabilities = ProviderCapabilities(
        context_window_tokens=20_000,
        max_output_tokens=1_000,
        safety_margin_tokens=1_000,
    )

    assembly = ContextAssembler().build(
        session,
        events_with_large_request,
        (),
        turn_id=TURN_ID,
        capabilities=capabilities,
        max_output_tokens=1_000,
    )

    assert assembly.request.messages[-1].content == request_content
    assert assembly.manifest.estimated_request_tokens <= capabilities.usable_context_tokens


def test_assembler_expands_target_to_include_required_tool_group() -> None:
    session = create_chat_session(
        session_id=SESSION_ID,
        title="Required tool group",
        created_at=NOW,
    )
    events_with_required_tool = (
        event(
            1,
            EventType.USER_MESSAGE_RECORDED,
            payload={"content": "Inspect the file"},
        ),
        *tool_batch(
            2,
            step=1,
            tool_call_id=UUID(int=24_001),
            provider_call_id="call-required",
            content="z" * 5_000,
        ),
        event(
            4,
            EventType.USER_MESSAGE_RECORDED,
            payload={"content": "Explain the result"},
        ),
    )
    capabilities = ProviderCapabilities(
        context_window_tokens=4_000,
        max_output_tokens=1_000,
        safety_margin_tokens=1_000,
    )

    assembly = ContextAssembler().build(
        session,
        events_with_required_tool,
        (),
        turn_id=TURN_ID,
        capabilities=capabilities,
        max_output_tokens=1_000,
    )

    assert assembly.manifest.tool_pairs_preserved
    assert assembly.manifest.estimated_request_tokens <= capabilities.usable_context_tokens


def test_assembler_rejects_orphan_tool_call() -> None:
    session = create_chat_session(
        session_id=SESSION_ID,
        title="Orphan call",
        created_at=NOW,
    )
    events_with_orphan_call = (
        event(
            1,
            EventType.USER_MESSAGE_RECORDED,
            payload={"content": "Inspect the file"},
        ),
        tool_batch(
            2,
            step=1,
            tool_call_id=UUID(int=24_101),
            provider_call_id="orphan-call",
            content="ignored",
        )[0],
        event(
            4,
            EventType.USER_MESSAGE_RECORDED,
            payload={"content": "Explain the result"},
        ),
    )

    with pytest.raises(ContextAssemblyError, match="tool group"):
        ContextAssembler().build(
            session,
            events_with_orphan_call,
            (),
            turn_id=TURN_ID,
            capabilities=ProviderCapabilities(),
            max_output_tokens=1_000,
        )


def test_assembler_rejects_orphan_tool_observation() -> None:
    session = create_chat_session(
        session_id=SESSION_ID,
        title="Orphan observation",
        created_at=NOW,
    )
    events_with_orphan_observation = (
        event(
            1,
            EventType.USER_MESSAGE_RECORDED,
            payload={"content": "Inspect the file"},
        ),
        tool_batch(
            2,
            step=1,
            tool_call_id=UUID(int=24_102),
            provider_call_id="orphan-observation",
            content="ignored",
        )[1],
        event(
            4,
            EventType.USER_MESSAGE_RECORDED,
            payload={"content": "Explain the result"},
        ),
    )

    with pytest.raises(ContextAssemblyError, match="tool group"):
        ContextAssembler().build(
            session,
            events_with_orphan_observation,
            (),
            turn_id=TURN_ID,
            capabilities=ProviderCapabilities(),
            max_output_tokens=1_000,
        )


def test_assembler_rejects_partial_multi_call_tool_group() -> None:
    session = create_chat_session(
        session_id=SESSION_ID,
        title="Partial tool batch",
        created_at=NOW,
    )
    step_id = UUID(int=24_200)
    events_with_partial_batch = (
        event(
            1,
            EventType.USER_MESSAGE_RECORDED,
            payload={"content": "Inspect two files"},
        ),
        event(
            2,
            EventType.DECISION_RECORDED,
            step_id=step_id,
            payload={
                "decision_type": "CALL_TOOL",
                "tool_call_id": str(UUID(int=24_201)),
                "provider_call_id": "call-a",
                "tool_name": "read_file",
                "arguments": {"path": "a.py"},
            },
        ),
        event(
            3,
            EventType.DECISION_RECORDED,
            step_id=step_id,
            payload={
                "decision_type": "CALL_TOOL",
                "tool_call_id": str(UUID(int=24_202)),
                "provider_call_id": "call-b",
                "tool_name": "read_file",
                "arguments": {"path": "b.py"},
            },
        ),
        event(
            4,
            EventType.OBSERVATION_RECORDED,
            step_id=step_id,
            payload={
                "tool_call_id": str(UUID(int=24_201)),
                "observation": {"status": "SUCCEEDED", "summary": "read a"},
            },
        ),
        event(
            5,
            EventType.USER_MESSAGE_RECORDED,
            payload={"content": "Explain the result"},
        ),
    )

    with pytest.raises(ContextAssemblyError, match="tool group"):
        ContextAssembler().build(
            session,
            events_with_partial_batch,
            (),
            turn_id=TURN_ID,
            capabilities=ProviderCapabilities(),
            max_output_tokens=1_000,
        )


def test_assembler_manifest_hash_is_stable_for_same_events() -> None:
    session = create_chat_session(
        session_id=SESSION_ID,
        title="Stable",
        created_at=NOW,
    )
    capabilities = ProviderCapabilities(
        context_window_tokens=8_000,
        max_output_tokens=800,
        safety_margin_tokens=200,
    )
    assembler = ContextAssembler()

    first = assembler.build(
        session,
        events(),
        (),
        turn_id=TURN_ID,
        capabilities=capabilities,
        max_output_tokens=800,
    )
    second = assembler.build(
        session,
        events(),
        (),
        turn_id=TURN_ID,
        capabilities=capabilities,
        max_output_tokens=800,
    )

    assert first.manifest.manifest_hash == second.manifest.manifest_hash
    assert first.request == second.request
    assert isinstance(first.request, ModelRequest)
