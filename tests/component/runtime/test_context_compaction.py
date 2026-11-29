import asyncio
import hashlib
from datetime import UTC, datetime
from uuid import UUID

import pytest

from codeturn.domain.context import SemanticContextSummary
from codeturn.domain.enums import ArtifactKind, TestStatus, ToolCallStatus
from codeturn.domain.event import SessionEvent
from codeturn.domain.message import AssistantMessage, UserMessage
from codeturn.domain.session import create_chat_session
from codeturn.domain.tooling import Observation, ToolEvidence
from codeturn.runtime.context_pipeline import ContextPipeline
from codeturn.runtime.evidence_compactor import TurnEvidenceCompactor
from codeturn.runtime.session_compactor import (
    ContextBudgetExhausted,
    ContextCompactionConfig,
    ContextSummaryInvalid,
    SessionContextCompactor,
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
    def __init__(self, *, end: int = 4) -> None:
        self.end = end

    async def summarize(self, request):
        return SemanticContextSummary(
            goal="Keep the parser contract",
            confirmed_decisions=("Use the existing public API",),
            constraints=("Do not touch migrations",),
            open_questions=("Why does the fixture fail?",),
            next_actions=("Inspect the latest test failure",),
            source_event_range=(request.source_event_range[0], self.end),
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
            session.model_copy(
                update={"session_context_artifact_id": summary.summary_artifact_id}
            )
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
        assert restored.confirmed_decisions == ("Use the existing public API",)
        assert restored.open_questions == ("Why does the fixture fail?",)
        assert any(
            "Keep the parser contract" in message.content for message in request.messages
        )
        assert compactor.estimate_request(request) <= 3000
        assert artifacts.items[0][0].kind is ArtifactKind.SUMMARY

    asyncio.run(scenario())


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
