import json
from collections.abc import Callable
from datetime import datetime
from uuid import UUID

from pydantic import ValidationError

from codeturn.domain.context import (
    ContextSummary,
    ContextSummaryRequest,
    EvidenceFacts,
    SemanticContextSummary,
)
from codeturn.domain.enums import ArtifactKind
from codeturn.domain.event import SessionEvent
from codeturn.domain.message import Message
from codeturn.domain.model import ModelRequest
from codeturn.domain.session import AgentSession
from codeturn.domain.tooling import ToolEvidence
from codeturn.ports.artifact_store import ArtifactStore
from codeturn.ports.context_summarizer import ContextSummarizer
from codeturn.runtime.evidence_compactor import TurnEvidenceCompactor


class ContextSummaryInvalid(ValueError):
    pass


class ContextBudgetExhausted(RuntimeError):
    pass


class ContextCompactionConfig:
    def __init__(
        self,
        *,
        trigger_ratio: float = 0.8,
        max_estimated_tokens: int = 12_000,
        max_summary_chars: int = 8_000,
        keep_recent_messages: int = 12,
        keep_recent_evidence: int = 6,
    ) -> None:
        if not 0 < trigger_ratio <= 1:
            raise ValueError("trigger_ratio must be in (0, 1]")
        if max_estimated_tokens < 100:
            raise ValueError("max_estimated_tokens is too small")
        self.trigger_ratio = trigger_ratio
        self.max_estimated_tokens = max_estimated_tokens
        self.max_summary_chars = max_summary_chars
        self.keep_recent_messages = keep_recent_messages
        self.keep_recent_evidence = keep_recent_evidence


class SessionContextCompactor:
    def __init__(
        self,
        *,
        artifacts: ArtifactStore,
        summarizer: ContextSummarizer,
        clock: Callable[[], datetime],
        id_factory: Callable[[], UUID],
        config: ContextCompactionConfig | None = None,
    ) -> None:
        self._artifacts = artifacts
        self._summarizer = summarizer
        self._clock = clock
        self._id_factory = id_factory
        self.config = config or ContextCompactionConfig()
        self._evidence_compactor = TurnEvidenceCompactor()

    async def compact(
        self,
        session: AgentSession,
        events: tuple[SessionEvent, ...],
        evidence: tuple[ToolEvidence, ...],
        *,
        messages: tuple[Message, ...] = (),
    ) -> ContextSummary:
        source_range = (
            (events[0].sequence, events[-1].sequence) if events else (0, 0)
        )
        facts = self._evidence_compactor.compact(evidence)
        message_text = tuple(message.content for message in messages)
        goal_hint = next(
            (
                message.content
                for message in reversed(messages)
                if message.role.value == "USER"
            ),
            "Continue the session",
        )[:800]
        semantic = await self._summarizer.summarize(
            ContextSummaryRequest(
                goal_hint=goal_hint,
                messages=message_text[-40:],
                facts=facts,
                source_event_range=source_range,
            )
        )
        if semantic.source_event_range != source_range:
            raise ContextSummaryInvalid(
                "semantic summary references events outside the compaction range"
            )
        summary = _merge(facts, semantic)
        encoded = summary.render().encode("utf-8")
        if len(encoded) > self.config.max_summary_chars:
            raise ContextSummaryInvalid("summary exceeds configured character limit")
        artifact = await self._artifacts.put(
            session_id=session.id,
            turn_id=events[-1].turn_id if events else None,
            kind=ArtifactKind.SUMMARY,
            media_type="application/json",
            content=encoded,
        )
        summary = summary.model_copy(
            update={"summary_artifact_id": artifact.artifact_id}
        )
        if self.estimate_text(summary.render()) > self.config.max_estimated_tokens:
            raise ContextBudgetExhausted("compacted context exceeds token budget")
        return summary

    async def load(self, session: AgentSession) -> ContextSummary | None:
        if session.session_context_artifact_id is None:
            return None
        reference = next(
            (
                item
                for item in await self._artifacts.list(session.id)
                if item.artifact_id == session.session_context_artifact_id
            ),
            None,
        )
        if reference is None or reference.kind is not ArtifactKind.SUMMARY:
            return None
        try:
            summary = ContextSummary.model_validate_json(
                (await self._artifacts.get(reference)).decode("utf-8")
            )
            return summary.model_copy(
                update={"summary_artifact_id": reference.artifact_id}
            )
        except (UnicodeDecodeError, ValidationError) as exc:
            raise ContextSummaryInvalid("stored context summary is invalid") from exc

    def should_compact(
        self,
        messages: tuple[Message, ...],
        evidence: tuple[ToolEvidence, ...],
        summary: ContextSummary | None,
    ) -> bool:
        estimated = self.estimate_text(
            "".join(message.content for message in messages)
            + json.dumps(
                [item.observation.model_dump(mode="json") for item in evidence],
                ensure_ascii=False,
            )
            + (summary.render() if summary is not None else "")
        )
        return estimated >= (
            self.config.max_estimated_tokens * self.config.trigger_ratio
        )

    def estimate_request(self, request: ModelRequest) -> int:
        return self.estimate_text(
            "".join(message.content for message in request.messages)
        )

    def ensure_request_fits(self, request: ModelRequest, max_tokens: int) -> None:
        if self.estimate_request(request) > max_tokens:
            raise ContextBudgetExhausted("context exceeds input token budget")

    def estimate_text(self, value: str) -> int:
        ascii_chars = sum(1 for character in value if ord(character) < 128)
        non_ascii = len(value) - ascii_chars
        return (ascii_chars + 3) // 4 + non_ascii


def _merge(
    facts: EvidenceFacts,
    semantic: SemanticContextSummary,
) -> ContextSummary:
    return ContextSummary(
        goal=semantic.goal,
        confirmed_decisions=semantic.confirmed_decisions,
        constraints=semantic.constraints,
        repository_facts=facts.repository_facts,
        modified_files=facts.modified_files,
        last_test_status=facts.last_test_status,
        failed_attempts=facts.failed_attempts,
        open_questions=semantic.open_questions,
        next_actions=semantic.next_actions,
        source_event_range=semantic.source_event_range,
    )
