import asyncio
import hashlib
import json
from datetime import UTC, datetime
from uuid import UUID

import pytest

from codeturn.adapters.model.summary import DeterministicContextSummarizer
from codeturn.domain.context import (
    SemanticContextSummary,
    SemanticNote,
    SummaryMessageAnchor,
)
from codeturn.domain.enums import ArtifactKind, EventType, TestStatus, ToolCallStatus
from codeturn.domain.event import SessionEvent
from codeturn.domain.message import AssistantMessage, UserMessage
from codeturn.domain.model import (
    ModelMessage,
    ModelRequest,
    PromptRole,
    ProviderCapabilities,
)
from codeturn.domain.session import create_chat_session
from codeturn.domain.tooling import Observation, ToolEvidence
from codeturn.runtime.context_assembler import ContextAssembler
from codeturn.runtime.context_pipeline import ContextPipeline
from codeturn.runtime.evidence_compactor import TurnEvidenceCompactor
from codeturn.runtime.session_compactor import (
    ContextBudgetExhausted,
    ContextCompactionConfig,
    ContextSummaryInvalid,
    SessionContextCompactor,
    select_summary_user_messages,
)

NOW = datetime(2026, 11, 29, 12, tzinfo=UTC)
SESSION_ID = UUID(int=20_001)
TURN_ID = UUID(int=20_002)


class ArtifactMemory:
    def __init__(self) -> None:
        self.items = []

    async def put(self, *, session_id, turn_id, kind, media_type, content):
        from codeturn.domain.artifacts import ArtifactRef

        artifact_id = UUID(int=30_000 + len(self.items) + 1)
        reference = ArtifactRef(
            artifact_id=artifact_id,
            session_id=session_id,
            turn_id=turn_id,
            kind=kind,
            media_type=media_type,
            size_bytes=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
            storage_ref=f"{artifact_id.hex}.json",
            created_at=NOW,
        )
        self.items.append((reference, content))
        return reference

    async def get(self, artifact):
        return next(content for reference, content in self.items if reference == artifact)

    async def list(self, session_id):
        return tuple(reference for reference, _ in self.items if reference.session_id == session_id)


class FixedSummarizer:
    def __init__(self, *, end: int | None = None) -> None:
        self.end = end

    async def summarize(self, request):
        return SemanticContextSummary(
            goal="Keep the parser contract",
            repository_notes=("Use the existing public API",),
            lookup_hints=("Inspect parser index",),
            semantic_notes=(
                SemanticNote(
                    text="The parser summary is derived evidence.",
                    source_event_range=request.source_event_range,
                ),
            ),
            source_event_range=(
                request.source_event_range[0],
                (
                    request.source_event_range[1]
                    if self.end is None
                    else self.end
                ),
            ),
        )


def evidence() -> tuple[ToolEvidence, ...]:
    return (
        ToolEvidence(
            tool_call_id=UUID(int=21_001),
            tool_name="apply_patch",
            arguments_digest="a" * 64,
            observation=Observation(
                status=ToolCallStatus.SUCCEEDED,
                summary="patch applied",
                structured_data={"changed_paths": ["src/value.py"]},
            ),
            recorded_at=NOW,
        ),
        ToolEvidence(
            tool_call_id=UUID(int=21_002),
            tool_name="run_tests",
            arguments_digest="b" * 64,
            observation=Observation(
                status=ToolCallStatus.SUCCEEDED,
                summary="tests failed with exit code 1",
                structured_data={
                    "exit_code": 1,
                    "tests_passed": 2,
                    "tests_failed": 1,
                },
            ),
            recorded_at=NOW,
        ),
    )


def events() -> tuple[SessionEvent, ...]:
    return tuple(
        SessionEvent(
            event_id=UUID(int=40_000 + sequence),
            session_id=SESSION_ID,
            turn_id=TURN_ID,
            sequence=sequence,
            type="OBSERVATION_RECORDED",
            created_at=NOW,
            payload={},
        )
        for sequence in range(1, 5)
    )


def events_with_early_constraint() -> tuple[SessionEvent, ...]:
    values = [
        SessionEvent(
            event_id=UUID(int=71_001),
            session_id=SESSION_ID,
            turn_id=TURN_ID,
            sequence=1,
            type=EventType.USER_MESSAGE_RECORDED,
            created_at=NOW,
            payload={
                "content": "MUST preserve the early API",
                "constraint": "MUST preserve the early API",
            },
        )
    ]
    for sequence in range(2, 61):
        values.append(
            SessionEvent(
                event_id=UUID(int=71_000 + sequence),
                session_id=SESSION_ID,
                turn_id=TURN_ID,
                sequence=sequence,
                type=EventType.USER_MESSAGE_RECORDED,
                created_at=NOW,
                payload={"content": f"user message {sequence}"},
            )
        )
    values.append(
        SessionEvent(
            event_id=UUID(int=71_061),
            session_id=SESSION_ID,
            turn_id=TURN_ID,
            sequence=61,
            type=EventType.USER_MESSAGE_RECORDED,
            created_at=NOW,
            payload={"content": "Current request"},
        )
    )
    return tuple(values)


class CapturingSummarizer(FixedSummarizer):
    def __init__(self) -> None:
        super().__init__()
        self.sequences: tuple[int, ...] = ()

    async def summarize(self, request):
        self.sequences = tuple(message.sequence for message in request.user_messages)
        return await super().summarize(request)


def tool_pair(
    sequence: int,
    *,
    index: int,
    tool_name: str,
    arguments: dict[str, object],
    structured_data: dict[str, object],
) -> tuple[SessionEvent, ...]:
    tool_call_id = UUID(int=60_000 + index)
    step_id = UUID(int=61_000 + index)
    return (
        SessionEvent(
            event_id=UUID(int=62_000 + sequence),
            session_id=SESSION_ID,
            turn_id=TURN_ID,
            step_id=step_id,
            sequence=sequence,
            type=EventType.DECISION_RECORDED,
            created_at=NOW,
            payload={
                "decision_type": "CALL_TOOL",
                "tool_call_id": str(tool_call_id),
                "provider_call_id": f"call-{index}",
                "tool_name": tool_name,
                "arguments": arguments,
                "arguments_digest": f"{index:064d}",
            },
        ),
        SessionEvent(
            event_id=UUID(int=62_000 + sequence + 1),
            session_id=SESSION_ID,
            turn_id=TURN_ID,
            step_id=step_id,
            sequence=sequence + 1,
            type=EventType.OBSERVATION_RECORDED,
            created_at=NOW,
            payload={
                "tool_call_id": str(tool_call_id),
                "tool_name": tool_name,
                "arguments_digest": f"{index:064d}",
                "observation": {
                    "status": "SUCCEEDED",
                    "summary": f"{tool_name} completed",
                    "structured_data": structured_data,
                    "artifact_refs": [],
                    "truncated": False,
                    "duration_ms": 1,
                    "error_code": None,
                    "made_progress": True,
                },
            },
        ),
    )


def rich_events(*, total: int | None = None) -> tuple[SessionEvent, ...]:
    tools = (
        (
            "read_file",
            {"path": "src/app.py", "start_line": 1, "end_line": 20},
            {"path": "src/app.py", "start_line": 1, "end_line": 20, "content": "value"},
        ),
        (
            "search_code",
            {"query": "repairpilot", "path": ".", "glob": "**/*.py"},
            {"matches": [{"path": "src/app.py", "line": 10, "preview": "repairpilot"}]},
        ),
        ("glob", {"pattern": "src/**/*.py"}, {"paths": ["src/app.py"]}),
        (
            "repository_overview",
            {"max_entries": 20},
            {
                "top_level": ["src"],
                "entry_files": ["pyproject.toml"],
                "file_types": {"Python": 1},
                "total_files": 1,
            },
        ),
        (
            "run_tests",
            {"targets": ["tests/test_app.py"]},
            {"command": ["pytest"], "exit_code": 1, "tests_failed": 1},
        ),
        (
            "apply_patch",
            {"unified_diff": "--- a/src/app.py\n+++ b/src/app.py\n"},
            {"changed_paths": ["src/app.py"], "patch_sha256": "a" * 64},
        ),
        (
            "git_diff",
            {"paths": ["src/app.py"]},
            {"changed_files": 1, "diff": "diff --git a/src/app.py b/src/app.py"},
        ),
    )
    values: list[SessionEvent] = [
        SessionEvent(
            event_id=UUID(int=62_001),
            session_id=SESSION_ID,
            turn_id=TURN_ID,
            sequence=1,
            type=EventType.USER_MESSAGE_RECORDED,
            created_at=NOW,
            payload={
                "content": "必须保留 API。Fix the parser.",
                "constraint": "必须保留 API",
            },
        ),
        SessionEvent(
            event_id=UUID(int=62_002),
            session_id=SESSION_ID,
            turn_id=TURN_ID,
            sequence=2,
            type=EventType.APPROVAL_GRANTED,
            created_at=NOW,
            payload={"tool_call_id": str(UUID(int=60_001))},
        ),
    ]
    sequence = 3
    for index, (tool_name, arguments, data) in enumerate(tools, start=1):
        values.extend(
            tool_pair(
                sequence,
                index=index,
                tool_name=tool_name,
                arguments=arguments,
                structured_data=data,
            )
        )
        sequence += 2
    if total is not None:
        while len(values) < total - 1:
            values.append(
                SessionEvent(
                    event_id=UUID(int=63_000 + len(values)),
                    session_id=SESSION_ID,
                    turn_id=TURN_ID,
                    sequence=len(values) + 1,
                    type=EventType.ASSISTANT_MESSAGE_RECORDED,
                    created_at=NOW,
                    payload={"content": "Should I continue investigating?"},
                )
            )
        values.append(
            SessionEvent(
                event_id=UUID(int=64_000),
                session_id=SESSION_ID,
                turn_id=TURN_ID,
                sequence=total,
                type=EventType.USER_MESSAGE_RECORDED,
                created_at=NOW,
                payload={"content": "Current request: explain the evidence."},
            )
        )
    return tuple(values)


def test_turn_evidence_compactor_keeps_latest_failure_and_modified_files() -> None:
    facts = TurnEvidenceCompactor().compact(evidence())

    assert facts.modified_files == ("src/value.py",)
    assert facts.last_test_status is TestStatus.FAILED
    assert facts.failed_attempts
    assert "run_tests" in facts.failed_attempts[-1]


def test_semantic_summary_rejects_invented_event_range() -> None:
    async def scenario() -> None:
        compactor = SessionContextCompactor(
            artifacts=ArtifactMemory(),  # pyright: ignore[reportArgumentType]
            summarizer=FixedSummarizer(end=99),
            clock=lambda: NOW,
            id_factory=lambda: UUID(int=50_001),
        )
        session = create_chat_session(
            session_id=SESSION_ID,
            title="Compaction",
            created_at=NOW,
        )
        with pytest.raises(ContextSummaryInvalid):
            await compactor.compact(
                session,
                events(),
                evidence(),
            )

    asyncio.run(scenario())


def test_compaction_preserves_events_and_rebuilds_context_within_budget() -> None:
    async def scenario() -> None:
        original_events = events()
        artifacts = ArtifactMemory()
        compactor = SessionContextCompactor(
            artifacts=artifacts,  # pyright: ignore[reportArgumentType]
            summarizer=FixedSummarizer(),
            clock=lambda: NOW,
            id_factory=lambda: UUID(int=50_002),
            config=ContextCompactionConfig(
                max_estimated_tokens=3000,
                max_summary_chars=4000,
                keep_recent_messages=4,
                keep_recent_evidence=2,
            ),
        )
        session = create_chat_session(
            session_id=SESSION_ID,
            title="Compaction",
            created_at=NOW,
        )
        messages = (
            UserMessage(
                message_id=UUID(int=22_001),
                session_id=SESSION_ID,
                turn_id=TURN_ID,
                content="Fix the parser",
                event_sequence=1,
                created_at=NOW,
            ),
            AssistantMessage(
                message_id=UUID(int=22_002),
                session_id=SESSION_ID,
                turn_id=TURN_ID,
                content="I will inspect it.",
                event_sequence=2,
                created_at=NOW,
            ),
        )
        summary = await compactor.compact(
            session,
            original_events,
            evidence(),
            messages=messages,
        )
        restored = await compactor.load(
            session.model_copy(update={"session_context_artifact_id": summary.summary_artifact_id})
        )
        assert restored is not None
        request = ContextPipeline().build(
            session,
            messages,
            evidence(),
            (),
            summary=restored,
            max_output_tokens=1000,
        )

        assert events() == original_events
        assert restored.modified_files == ("src/value.py",)
        assert restored.confirmed_decisions == ()
        assert restored.semantic_notes
        assert any(
            note.text == "Inspect parser index"
            for note in restored.semantic_notes
        )
        assert restored.open_gaps == ()
        assert any(
            "Fix the parser" in (message.content or "")
            for message in request.messages
        )
        assert compactor.estimate_request(request) <= 3000
        assert artifacts.items[0][0].kind is ArtifactKind.SUMMARY

    asyncio.run(scenario())


def test_three_compactions_inherit_goal_constraints_decisions_and_tool_facts() -> None:
    async def scenario() -> None:
        compactor = SessionContextCompactor(
            artifacts=ArtifactMemory(),  # pyright: ignore[reportArgumentType]
            summarizer=FixedSummarizer(),
            clock=lambda: NOW,
            id_factory=lambda: UUID(int=50_010),
            config=ContextCompactionConfig(max_summary_chars=20_000),
        )
        session = create_chat_session(
            session_id=SESSION_ID,
            title="Repeated compaction",
            created_at=NOW,
        )
        original_events = rich_events()

        summaries = [
            await compactor.compact(session, original_events, ())
            for _ in range(3)
        ]

        for summary in summaries:
            assert summary.session_goal.text == "必须保留 API。Fix the parser."
            assert summary.confirmed_decisions
            assert summary.constraints
            assert summary.source_event_range == (1, len(original_events))
            assert summary.workspace_generation == 1
            assert summary.has_valid_manifest_hash
            facts = " ".join(summary.repository_facts)
            for tool_name in (
                "read_file",
                "search_code",
                "glob",
                "repository_overview",
                "run_tests",
                "apply_patch",
                "git_diff",
            ):
                assert tool_name in facts
                assert not any("Should I" in gap for gap in summary.open_gaps)

    asyncio.run(scenario())


def test_summary_v3_keeps_constraint_after_forty_messages() -> None:
    async def scenario() -> None:
        summarizer = CapturingSummarizer()
        compactor = SessionContextCompactor(
            artifacts=ArtifactMemory(),  # pyright: ignore[reportArgumentType]
            summarizer=summarizer,
            clock=lambda: NOW,
            id_factory=lambda: UUID(int=71_100),
            config=ContextCompactionConfig(max_summary_input_chars=8_000),
        )
        session = create_chat_session(
            session_id=SESSION_ID,
            title="Long constraint",
            created_at=NOW,
        )
        events = events_with_early_constraint()

        summary = await compactor.compact(session, events, ())

        assert summary.schema_version == "continuity-summary-v3"
        assert any(
            item.text == "MUST preserve the early API"
            and item.source_event_ids
            for item in summary.constraints
        )
        assert all(
            note.source_event_range[0] <= note.source_event_range[1]
            for note in summary.semantic_notes
        )
        assert summarizer.sequences[0] == 1
        assert summarizer.sequences[-1] == 61

    asyncio.run(scenario())


def test_default_summary_budget_handles_long_non_ascii_goal() -> None:
    async def scenario() -> None:
        session = create_chat_session(
            session_id=SESSION_ID,
            title="Long unicode goal",
            created_at=NOW,
        )
        events = (
            SessionEvent(
                event_id=UUID(int=72_001),
                session_id=SESSION_ID,
                turn_id=TURN_ID,
                sequence=1,
                type=EventType.USER_MESSAGE_RECORDED,
                created_at=NOW,
                payload={
                    "content": (
                        "必须保留中文目标。"
                        + ("分析失败测试。" * 6_500)
                    )
                },
            ),
        )
        compactor = SessionContextCompactor(
            artifacts=ArtifactMemory(),  # pyright: ignore[reportArgumentType]
            summarizer=DeterministicContextSummarizer(),
            clock=lambda: NOW,
            id_factory=lambda: UUID(int=72_100),
        )

        summary = await compactor.compact(session, events, ())

        assert summary.session_goal.text
        assert summary.current_objective.text
        assert len(summary.session_goal.text) <= 8000
        assert len(summary.current_objective.text) <= 2000
        assembly = ContextAssembler().build(
            session,
            events,
            (),
            turn_id=TURN_ID,
            capabilities=ProviderCapabilities(
                context_window_tokens=64_000,
                max_output_tokens=6_000,
                safety_margin_tokens=2_000,
            ),
            max_output_tokens=6_000,
            summary=summary,
        )
        assert assembly.manifest.estimated_request_tokens <= 56_000

    asyncio.run(scenario())


def test_summary_input_fallback_preserves_first_marker_and_latest_message() -> None:
    messages = (
        SummaryMessageAnchor(
            event_id=UUID(int=73_001),
            sequence=1,
            content="first" + ("x" * 116),
        ),
        SummaryMessageAnchor(
            event_id=UUID(int=73_002),
            sequence=2,
            content="MUST preserve this constraint",
        ),
        *(
            SummaryMessageAnchor(
                event_id=UUID(int=73_100 + sequence),
                sequence=sequence,
                content="filler" + ("z" * 96),
            )
            for sequence in range(3, 24)
        ),
        SummaryMessageAnchor(
            event_id=UUID(int=73_024),
            sequence=24,
            content="latest" + ("y" * 116),
        ),
    )

    selected = select_summary_user_messages(messages, max_chars=300)

    assert [message.sequence for message in selected] == [1, 2, 24]


def test_context_assembler_renders_continuity_content_not_only_metadata() -> None:
    async def scenario() -> None:
        events = events_with_early_constraint()
        session = create_chat_session(
            session_id=SESSION_ID,
            title="Continuity render",
            created_at=NOW,
        )
        summary = await SessionContextCompactor(
            artifacts=ArtifactMemory(),  # pyright: ignore[reportArgumentType]
            summarizer=FixedSummarizer(),
            clock=lambda: NOW,
            id_factory=lambda: UUID(int=71_101),
        ).compact(session, events, ())

        assembly = ContextAssembler().build(
            session,
            events,
            (),
            turn_id=TURN_ID,
            capabilities=ProviderCapabilities(),
            max_output_tokens=1_000,
            summary=summary,
        )

        system = assembly.request.messages[0].content
        assert system is not None
        assert "Continuity Summary" in system
        assert "MUST preserve the early API" in system

    asyncio.run(scenario())


def test_stale_or_invalid_summary_is_ignored() -> None:
    async def scenario() -> None:
        artifacts = ArtifactMemory()
        compactor = SessionContextCompactor(
            artifacts=artifacts,  # pyright: ignore[reportArgumentType]
            summarizer=FixedSummarizer(),
            clock=lambda: NOW,
            id_factory=lambda: UUID(int=50_011),
        )
        session = create_chat_session(
            session_id=SESSION_ID,
            title="Invalid summary",
            created_at=NOW,
        )
        old = await artifacts.put(
            session_id=session.id,
            turn_id=TURN_ID,
            kind=ArtifactKind.SUMMARY,
            media_type="application/json",
            content=json.dumps({"goal": "legacy summary"}).encode("utf-8"),
        )

        assert (
            await compactor.load(
                session.model_copy(update={"session_context_artifact_id": old.artifact_id})
            )
            is None
        )

    asyncio.run(scenario())


def test_summary_is_invalidated_after_workspace_generation_changes() -> None:
    async def scenario() -> None:
        compactor = SessionContextCompactor(
            artifacts=ArtifactMemory(),  # pyright: ignore[reportArgumentType]
            summarizer=FixedSummarizer(),
            clock=lambda: NOW,
            id_factory=lambda: UUID(int=50_013),
            config=ContextCompactionConfig(max_summary_chars=20_000),
        )
        session = create_chat_session(
            session_id=SESSION_ID,
            title="Workspace invalidation",
            created_at=NOW,
        )
        original = rich_events()
        summary = await compactor.compact(session, original, ())
        changed = (
            *original,
            *tool_pair(
                len(original) + 1,
                index=8,
                tool_name="apply_patch",
                arguments={"unified_diff": "--- a/src/app.py\n+++ b/src/app.py\n"},
                structured_data={
                    "changed_paths": ["src/app.py"],
                    "patch_sha256": "b" * 64,
                },
            ),
        )

        restored = await compactor.load(
            session.model_copy(
                update={"session_context_artifact_id": summary.summary_artifact_id}
            ),
            changed,
        )

        assert restored is None

    asyncio.run(scenario())


def test_336_event_session_rebuilds_manifest_and_current_request() -> None:
    async def scenario() -> None:
        compactor = SessionContextCompactor(
            artifacts=ArtifactMemory(),  # pyright: ignore[reportArgumentType]
            summarizer=FixedSummarizer(),
            clock=lambda: NOW,
            id_factory=lambda: UUID(int=50_012),
            config=ContextCompactionConfig(max_summary_chars=20_000),
        )
        session = create_chat_session(
            session_id=SESSION_ID,
            title="Legacy rebuild",
            created_at=NOW,
        )
        legacy_events = rich_events(total=336)

        summary = await compactor.rebuild(session, legacy_events)
        assembly = ContextAssembler().build(
            session,
            legacy_events,
            (),
            turn_id=TURN_ID,
            capabilities=ProviderCapabilities(),
            max_output_tokens=1_000,
            summary=summary,
        )

        assert len(legacy_events) == 336
        assert summary.source_event_range == (1, 336)
        assert summary.has_valid_manifest_hash
        assert summary.workspace_generation == 1
        assert assembly.request.messages[-1].content == (
            "Current request: explain the evidence."
        )
        assert assembly.manifest.current_request_preserved

    asyncio.run(scenario())


def test_compaction_trigger_uses_actual_request_and_remaining_budget() -> None:
    compactor = SessionContextCompactor(
        artifacts=ArtifactMemory(),  # pyright: ignore[reportArgumentType]
        summarizer=FixedSummarizer(),
        clock=lambda: NOW,
        id_factory=lambda: UUID(int=50_003),
    )
    request = ModelRequest(
        messages=(
            ModelMessage(
                role=PromptRole.SYSTEM,
                content="system " + ("x" * 8000),
            ),
            ModelMessage(role=PromptRole.USER, content="你好"),
        ),
        max_output_tokens=1000,
    )

    assert compactor.should_compact_request(
        request,
        usable_context_tokens=2000,
    )


def test_cannot_fit_after_compaction_fails_with_budget_exhausted() -> None:
    async def scenario() -> None:
        compactor = SessionContextCompactor(
            artifacts=ArtifactMemory(),  # pyright: ignore[reportArgumentType]
            summarizer=FixedSummarizer(),
            clock=lambda: NOW,
            id_factory=lambda: UUID(int=50_003),
            config=ContextCompactionConfig(max_estimated_tokens=3000),
        )
        session = create_chat_session(
            session_id=SESSION_ID,
            title="Budget",
            created_at=NOW,
        )
        request = ContextPipeline().build(
            session,
            (
                UserMessage(
                    message_id=UUID(int=22_003),
                    session_id=SESSION_ID,
                    turn_id=TURN_ID,
                    content="x" * 20_000,
                    event_sequence=1,
                    created_at=NOW,
                ),
            ),
            (),
            (),
            max_output_tokens=1000,
        )
        with pytest.raises(ContextBudgetExhausted):
            compactor.ensure_request_fits(request, 100)

    asyncio.run(scenario())
