import hashlib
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
    SemanticNote,
    SummaryMessageAnchor,
)
from codeturn.domain.context_ledger import EvidenceLedger, StateAnchor, WorkingState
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
        max_summary_chars: int = 32_000,
        max_summary_input_chars: int = 80_000,
        keep_recent_messages: int = 12,
        keep_recent_evidence: int = 6,
    ) -> None:
        if not 0 < trigger_ratio <= 1:
            raise ValueError("trigger_ratio must be in (0, 1]")
        if max_estimated_tokens < 100:
            raise ValueError("max_estimated_tokens is too small")
        if max_summary_input_chars < 4_000:
            raise ValueError("max_summary_input_chars is too small")
        self.trigger_ratio = trigger_ratio
        self.max_estimated_tokens = max_estimated_tokens
        self.max_summary_chars = max_summary_chars
        self.max_summary_input_chars = max_summary_input_chars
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
        return await self._rebuild(
            session,
            events,
            evidence=evidence,
            messages=messages,
        )

    async def rebuild(
        self,
        session: AgentSession,
        events: tuple[SessionEvent, ...],
    ) -> ContextSummary:
        return await self._rebuild(session, events)

    async def _rebuild(
        self,
        session: AgentSession,
        events: tuple[SessionEvent, ...],
        *,
        evidence: tuple[ToolEvidence, ...] = (),
        messages: tuple[Message, ...] = (),
    ) -> ContextSummary:
        source_range = (events[0].sequence, events[-1].sequence) if events else (0, 0)
        ledger = EvidenceLedger.from_events(events)
        turn_id = next(
            (event.turn_id for event in reversed(events) if event.turn_id is not None),
            session.id,
        )
        working_state = WorkingState.from_events(
            events,
            turn_id=turn_id,
            ledger=ledger,
        )
        facts = _merge_evidence_facts(
            self._evidence_compactor.compact_ledger(ledger),
            self._evidence_compactor.compact(evidence),
        )
        event_user_messages = tuple(
            SummaryMessageAnchor(
                event_id=event.event_id,
                sequence=event.sequence,
                content=str(event.payload["content"]),
            )
            for event in events
            if event.type.value == "USER_MESSAGE_RECORDED"
            and isinstance(event.payload.get("content"), str)
        )
        event_ids_by_sequence = {
            event.sequence: event.event_id for event in events
        }
        message_user_messages = tuple(
            SummaryMessageAnchor(
                event_id=event_ids_by_sequence[message.event_sequence],
                sequence=message.event_sequence,
                content=message.content,
            )
            for message in messages
            if message.role.value == "USER"
            and message.event_sequence in event_ids_by_sequence
        )
        user_messages = _dedupe_summary_messages(
            (*event_user_messages, *message_user_messages)
        )
        goal_hint = (
            working_state.original_goal
            if working_state.original_goal != "Continue the session"
            else (
                user_messages[0].content
                if user_messages
                else "Continue the session"
            )
        )
        goal_hint = (
            goal_hint
            if len(goal_hint) <= 8_000
            else f"{goal_hint[:7_999]}…"
        )
        summary_messages = select_summary_user_messages(
            user_messages,
            max_chars=self.config.max_summary_input_chars,
        )
        semantic = await self._summarizer.summarize(
            ContextSummaryRequest(
                goal_hint=goal_hint,
                user_messages=summary_messages,
                facts=facts,
                source_event_range=source_range,
            )
        )
        if semantic.source_event_range != source_range:
            raise ContextSummaryInvalid(
                "semantic summary references events outside the compaction range"
            )
        summary = _merge(
            facts,
            semantic,
            working_state=working_state,
            goal_hint=goal_hint,
            source_event_range=source_range,
            workspace_generation=ledger.workspace_generation,
            created_at=self._clock(),
        )
        rendered = summary.render()
        if len(rendered) > self.config.max_summary_chars:
            raise ContextSummaryInvalid("summary exceeds configured character limit")
        encoded = rendered.encode("utf-8")
        artifact = await self._artifacts.put(
            session_id=session.id,
            turn_id=events[-1].turn_id if events else None,
            kind=ArtifactKind.SUMMARY,
            media_type="application/json",
            content=encoded,
        )
        summary = summary.model_copy(update={"summary_artifact_id": artifact.artifact_id})
        if self.estimate_text(summary.render()) > self.config.max_estimated_tokens:
            raise ContextBudgetExhausted("compacted context exceeds token budget")
        return summary

    async def load(
        self,
        session: AgentSession,
        events: tuple[SessionEvent, ...] = (),
    ) -> ContextSummary | None:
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
            content = await self._artifacts.get(reference)
            if hashlib.sha256(content).hexdigest() != reference.sha256:
                return None
            summary = ContextSummary.model_validate_json(content.decode("utf-8"))
        except (OSError, UnicodeDecodeError, ValidationError, ValueError):
            return None
        if not summary.has_valid_manifest_hash:
            return None
        if events:
            ledger = EvidenceLedger.from_events(events)
            if summary.workspace_generation != ledger.workspace_generation:
                return None
            if summary.source_event_range[1] > events[-1].sequence:
                return None
        return summary.model_copy(update={"summary_artifact_id": reference.artifact_id})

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
        return estimated >= (self.config.max_estimated_tokens * self.config.trigger_ratio)

    def should_compact_request(
        self,
        request: ModelRequest,
        *,
        usable_context_tokens: int,
    ) -> bool:
        if usable_context_tokens <= 0:
            raise ValueError("usable_context_tokens must be positive")
        estimated = self.estimate_request(request)
        return estimated >= usable_context_tokens * self.config.trigger_ratio

    def estimate_request(self, request: ModelRequest) -> int:
        return self.estimate_text(
            json.dumps(
                request.model_dump(mode="json"),
                ensure_ascii=False,
                separators=(",", ":"),
            )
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
    *,
    working_state: WorkingState,
    goal_hint: str,
    source_event_range: tuple[int, int],
    workspace_generation: int,
    created_at: datetime,
) -> ContextSummary:
    current_objective_text = (
        goal_hint
        if working_state.original_goal == "Continue the session"
        else working_state.current_request
    )
    if len(current_objective_text) > 2_000:
        current_objective_text = f"{current_objective_text[:1_999]}…"
    goal_text = working_state.session_goal_anchor.text
    truncation_notes: tuple[SemanticNote, ...] = ()
    if len(goal_text) > 8_000:
        goal_text = f"{goal_text[:7_999]}…"
        truncation_notes = (
            SemanticNote(
                text=(
                    "Session goal text was shortened in this derived summary; "
                    "the source Event range remains authoritative."
                ),
                source_event_range=source_event_range,
            ),
        )
    summary = ContextSummary(
        session_goal=working_state.session_goal_anchor.model_copy(
            update={"text": goal_text}
        ),
        current_objective=StateAnchor(
            kind=working_state.current_request_anchor.kind,
            text=current_objective_text,
            source_event_ids=working_state.current_request_anchor.source_event_ids,
            status=working_state.current_request_anchor.status,
        ),
        confirmed_decisions=working_state.confirmed_decisions,
        constraints=working_state.constraints,
        repository_facts=facts.repository_facts,
        modified_files=facts.modified_files,
        last_test_status=facts.last_test_status,
        failed_attempts=facts.failed_attempts,
        open_gaps=working_state.open_gaps,
        next_actions=working_state.next_actions,
        semantic_notes=(
            *semantic.semantic_notes,
            *(
                SemanticNote(text=item, source_event_range=semantic.source_event_range)
                for item in semantic.repository_notes
            ),
            *(
                SemanticNote(text=item, source_event_range=semantic.source_event_range)
                for item in semantic.failure_notes
            ),
            *(
                SemanticNote(text=item, source_event_range=semantic.source_event_range)
                for item in semantic.lookup_hints
            ),
            *truncation_notes,
        ),
        covered_event_segments=(source_event_range,),
        source_event_range=source_event_range,
        workspace_generation=workspace_generation,
        manifest_hash="0" * 64,
        compaction_level=4,
        created_at=created_at,
    )
    return summary.model_copy(update={"manifest_hash": summary.compute_manifest_hash()})


def _merge_evidence_facts(
    event_facts: EvidenceFacts,
    provided_facts: EvidenceFacts,
) -> EvidenceFacts:
    return EvidenceFacts(
        tool_calls=_dedupe((*event_facts.tool_calls, *provided_facts.tool_calls))[-200:],
        modified_files=_dedupe(
            (*event_facts.modified_files, *provided_facts.modified_files)
        ),
        repository_facts=_dedupe(
            (*event_facts.repository_facts, *provided_facts.repository_facts)
        )[-200:],
        last_test_status=(
            event_facts.last_test_status
            if event_facts.last_test_status.value != "UNKNOWN"
            else provided_facts.last_test_status
        ),
        failed_attempts=_dedupe(
            (*event_facts.failed_attempts, *provided_facts.failed_attempts)
        )[-100:],
    )


def _dedupe(values: tuple[str, ...]) -> tuple[str, ...]:
    result: list[str] = []
    for value in values:
        if value and value not in result:
            result.append(value)
    return tuple(result)


def _dedupe_summary_messages(
    values: tuple[SummaryMessageAnchor, ...],
) -> tuple[SummaryMessageAnchor, ...]:
    result: list[SummaryMessageAnchor] = []
    seen: set[UUID] = set()
    for value in values:
        if value.event_id not in seen:
            result.append(value)
            seen.add(value.event_id)
    return tuple(result)


def select_summary_user_messages(
    messages: tuple[SummaryMessageAnchor, ...],
    *,
    max_chars: int,
) -> tuple[SummaryMessageAnchor, ...]:
    if sum(len(message.content) for message in messages) <= max_chars:
        return messages

    marker_terms = (
        "must ",
        "must not",
        "do not",
        "不要",
        "必须",
        "禁止",
        "constraint",
    )
    indexes = {0, *range(max(len(messages) - 20, 0), len(messages))}
    indexes.update(
        index
        for index, message in enumerate(messages)
        if any(term in message.content.casefold() for term in marker_terms)
    )
    selected = [
        message
        for index, message in enumerate(messages)
        if index in indexes
    ]
    if sum(len(message.content) for message in selected) <= max_chars:
        return tuple(selected)

    fallback_indexes = {
        0,
        len(messages) - 1,
        *(
            index
            for index, message in enumerate(messages)
            if any(term in message.content.casefold() for term in marker_terms)
        ),
    }
    fallback = (
        message
        for index, message in enumerate(messages)
        if index in fallback_indexes
    )
    bounded: list[SummaryMessageAnchor] = []
    used = 0
    for message in fallback:
        used += len(message.content)
        if used > max_chars:
            raise ContextBudgetExhausted(
                "protected user messages exceed summary input budget"
            )
        bounded.append(message)
    return tuple(bounded)
