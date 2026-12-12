import asyncio
import hashlib
import re
from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any, TypeVar, cast
from uuid import UUID

from pydantic import ValidationError

from codeturn.domain.budgets import budget_exhaustion
from codeturn.domain.checkpoint import TurnCheckpoint
from codeturn.domain.context import ContextSummary
from codeturn.domain.context_ledger import EvidenceLedger
from codeturn.domain.decision import CallToolDecision, RespondDecision
from codeturn.domain.enums import (
    ApprovalDecision,
    ArtifactKind,
    BudgetKind,
    EventType,
    PolicyDecision,
    SessionMode,
    ToolCallStatus,
    TurnStatus,
)
from codeturn.domain.errors import ErrorCode, SessionNotFound
from codeturn.domain.event import SessionEvent
from codeturn.domain.message import AssistantMessage, Message
from codeturn.domain.model import ModelResponse, ProviderCapabilities
from codeturn.domain.model_protocol import normalize_model_response
from codeturn.domain.progress import (
    assess_evidence_progress,
    post_test_read_only_streak,
)
from codeturn.domain.session import AgentSession
from codeturn.domain.tooling import (
    Observation,
    ToolEvidence,
    ToolExecutionScope,
    arguments_digest,
)
from codeturn.domain.turn import (
    AgentTurn,
    PendingApproval,
    TurnOutcome,
    transition_turn,
)
from codeturn.ports.artifact_store import ArtifactStore
from codeturn.ports.checkpoint_store import CheckpointStore
from codeturn.ports.model_provider import (
    ModelFailureKind,
    ModelProvider,
    ModelProviderError,
)
from codeturn.ports.session_store import SessionRepository
from codeturn.runtime.context_assembler import (
    ContextAssembler,
    ContextAssemblyError,
    estimate_request_tokens,
)
from codeturn.runtime.context_pipeline import ContextPipeline
from codeturn.runtime.event_reader import list_all_events
from codeturn.runtime.session_compactor import (
    ContextBudgetExhausted,
    SessionContextCompactor,
)
from codeturn.runtime.tool_intent import ReusableEvidence, find_reusable_evidence
from codeturn.runtime.tools.registry import ToolRuntime

T = TypeVar("T")
_SIMPLE_REQUEST_PATTERN = re.compile(
    r"^(?:你好|您好|嗨|哈喽|在吗|谢谢|感谢|多谢|好的|收到|明白|"
    r"hi|hello|hey|thanks|thank you|ok|okay|嗯+|？|\?)"
    r"[\s!！。,.，?？]*$",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class _StepContext:
    step_id: UUID
    step_index: int


class _TurnInterrupted(Exception):
    def __init__(self, budget_kind: BudgetKind | None = None) -> None:
        self.budget_kind = budget_kind
        super().__init__("turn execution interrupted")


class TurnRunner:
    _repository: SessionRepository
    _provider: ModelProvider
    _clock: Callable[[], datetime]
    _id_factory: Callable[[], UUID]
    _tool_runtime: ToolRuntime | None
    _context_pipeline: ContextPipeline
    _context_assembler: ContextAssembler
    _is_cancelled: Callable[[UUID], bool]
    _wait_for_cancel: Callable[[UUID], Coroutine[Any, Any, None]]
    _checkpoint_store: CheckpointStore | None
    _artifact_store: ArtifactStore | None
    _context_compactor: SessionContextCompactor | None

    def __init__(
        self,
        *,
        repository: SessionRepository,
        provider: ModelProvider,
        clock: Callable[[], datetime],
        id_factory: Callable[[], UUID],
        tool_runtime: ToolRuntime | None = None,
        context_pipeline: ContextPipeline | None = None,
        context_assembler: ContextAssembler | None = None,
        is_cancelled: Callable[[UUID], bool] | None = None,
        wait_for_cancel: Callable[[UUID], Coroutine[Any, Any, None]] | None = None,
        checkpoint_store: CheckpointStore | None = None,
        artifact_store: ArtifactStore | None = None,
        context_compactor: SessionContextCompactor | None = None,
    ) -> None:
        self._repository = repository
        self._provider = provider
        self._clock = clock
        self._id_factory = id_factory
        self._tool_runtime = tool_runtime
        self._context_pipeline = context_pipeline or ContextPipeline()
        self._context_assembler = context_assembler or ContextAssembler()
        self._is_cancelled: Callable[[UUID], bool] = (
            is_cancelled if is_cancelled is not None else _never_cancelled
        )
        self._wait_for_cancel = (
            wait_for_cancel if wait_for_cancel is not None else _never_cancelled_async
        )
        self._checkpoint_store = checkpoint_store
        self._artifact_store = artifact_store
        self._context_compactor = context_compactor

    async def run(self, session: AgentSession, turn: AgentTurn) -> AgentTurn:
        messages = await self._repository.list_messages(session.id)
        events = await list_all_events(self._repository, session.id)
        evidence = _evidence_from_events(events)
        summary = (
            await self._context_compactor.load(session, events)
            if self._context_compactor is not None
            else None
        )
        return await self._run_loop(session, turn, messages, evidence, summary)

    async def replay_model_output(
        self,
        session: AgentSession,
        turn: AgentTurn,
        *,
        step_id: UUID,
        step_index: int,
        artifact_id: UUID,
        expected_sha256: str,
    ) -> AgentTurn:
        if self._artifact_store is None:
            return await self._fail(
                session,
                turn,
                "CHECKPOINT_INVALID",
                "model output artifact store is unavailable",
                step_id=step_id,
            )
        artifact = next(
            (
                item
                for item in await self._artifact_store.list(session.id)
                if item.artifact_id == artifact_id
                and item.kind is ArtifactKind.MODEL_OUTPUT
            ),
            None,
        )
        if artifact is None or artifact.sha256 != expected_sha256:
            return await self._fail(
                session,
                turn,
                "CHECKPOINT_INVALID",
                "model output artifact is missing or inconsistent",
                step_id=step_id,
            )
        try:
            content = await self._artifact_store.get(artifact)
        except Exception:
            return await self._fail(
                session,
                turn,
                "CHECKPOINT_INVALID",
                "model output artifact cannot be read",
                step_id=step_id,
            )
        if hashlib.sha256(content).hexdigest() != expected_sha256:
            return await self._fail(
                session,
                turn,
                "CHECKPOINT_INVALID",
                "model output artifact hash does not match",
                step_id=step_id,
            )
        try:
            response = _decode_model_output(content)
        except Exception:
            turn = await self._record(
                session,
                turn,
                EventType.DECISION_REJECTED,
                {
                    "error_code": "ACTION_INVALID",
                    "message": "persisted model output is invalid",
                },
                step_id=step_id,
            )
            return await self._fail(
                session,
                turn,
                "ACTION_INVALID",
                "persisted model output is invalid",
                step_id=step_id,
            )

        step = _StepContext(step_id=step_id, step_index=step_index)
        messages = await self._repository.list_messages(session.id)
        events = await list_all_events(self._repository, session.id)
        evidence = _evidence_from_events(events)
        summary = (
            await self._context_compactor.load(session, events)
            if self._context_compactor is not None
            else None
        )
        turn, evidence, stop = await self._continue_model_response(
            session,
            turn,
            response,
            evidence,
            step,
            allow_tools=not _is_simple_request(messages, turn.id),
        )
        if stop:
            return turn
        return await self._run_loop(session, turn, messages, evidence, summary)

    async def resume_after_approval(
        self,
        session: AgentSession,
        turn: AgentTurn,
        *,
        decision: ApprovalDecision,
        reason: str,
    ) -> AgentTurn:
        pending = turn.pending_approval
        if turn.status is not TurnStatus.WAITING_APPROVAL or pending is None:
            raise ValueError("turn is not waiting for approval")
        events = await list_all_events(self._repository, session.id)
        matching = _approval_decision(events, pending.tool_call_id)
        if matching is None:
            return await self._fail(
                session,
                turn,
                "APPROVAL_NOT_PENDING",
                "approval decision facts are unavailable",
            )
        if _tool_was_started(events, pending.tool_call_id):
            return await self._fail(
                session,
                turn,
                "TOOL_RESULT_UNCERTAIN",
                "approved tool has an uncertain previous execution",
            )
        messages = await self._repository.list_messages(session.id)
        evidence = _evidence_from_events(events)
        summary = (
            await self._context_compactor.load(session, events)
            if self._context_compactor is not None
            else None
        )
        running = transition_turn(
            turn,
            TurnStatus.RUNNING,
            at=self._clock(),
            expected_version=turn.version,
        )
        step_id = matching.step_id or self._id_factory()
        running = await self._record(
            session,
            running,
            (
                EventType.APPROVAL_GRANTED
                if decision is ApprovalDecision.APPROVE
                else EventType.APPROVAL_DENIED
            ),
            {
                "tool_call_id": str(pending.tool_call_id),
                "decision_reason": reason,
            },
            step_id=step_id,
        )
        checkpoint = (
            await self._checkpoint_store.latest(turn.id)
            if self._checkpoint_store is not None
            else None
        )
        running = await self._record(
            session,
            running,
            EventType.TURN_RESUMED,
            {
                "resume_kind": "APPROVAL",
                "resume_action": "CONTINUE",
                "classification": "SAFE_TO_CONTINUE",
                "checkpoint_id": (
                    str(checkpoint.checkpoint_id) if checkpoint is not None else None
                ),
                "step_index": matching.payload.get("step_index"),
            },
            step_id=step_id,
        )
        if decision is ApprovalDecision.DENY:
            observation = Observation(
                status=ToolCallStatus.DENIED,
                summary=f"operator denied tool execution: {reason[:500]}",
            )
            running = await self._record_observation(
                session,
                running,
                pending.tool_call_id,
                pending.tool_name,
                pending.arguments_digest,
                observation,
                step_id,
            )
            evidence = (
                *evidence,
                ToolEvidence(
                    tool_call_id=pending.tool_call_id,
                    provider_call_id=pending.provider_call_id,
                    step_id=step_id,
                    tool_name=pending.tool_name,
                    arguments=dict(matching.payload.get("arguments", {})),
                    arguments_digest=pending.arguments_digest,
                    observation=observation,
                    recorded_at=self._clock(),
                ),
            )
            return await self._continue_batch_after_approval(
                session,
                running,
                evidence,
                step_id=step_id,
                step_index=_step_index(matching),
                messages=messages,
                summary=summary,
            )

        if self._tool_runtime is None:
            return await self._fail(
                session,
                running,
                "TOOL_DENIED",
                "tool runtime is unavailable",
            )
        try:
            call = CallToolDecision(
                tool_name=str(matching.payload["tool_name"]),
                arguments=dict(matching.payload["arguments"]),
                reason=str(matching.payload["reason"]),
                provider_call_id=pending.provider_call_id,
            )
        except KeyError, TypeError, ValueError, ValidationError:
            return await self._fail(
                session,
                running,
                "ACTION_INVALID",
                "approved tool decision is invalid",
            )
        scope = ToolExecutionScope(
            session_id=session.id,
            turn_id=turn.id,
            tool_call_id=pending.tool_call_id,
            workspace_ref=session.workspace_ref,
            allowed_paths=session.allowed_paths,
            test_command=session.test_command,
        )
        prepared = self._tool_runtime.prepare(call, scope)
        if prepared.arguments_digest != pending.arguments_digest:
            return await self._fail(
                session,
                running,
                "TOOL_ARGUMENT_INVALID",
                "approved tool arguments changed",
            )
        approved_events = await list_all_events(self._repository, session.id)
        exhausted = budget_exhaustion(
            running.budget,
            running.budget_usage,
            starting_tool_call=True,
            active_elapsed_seconds=_active_elapsed_seconds(
                approved_events,
                running.id,
                self._clock(),
            ),
        )
        if exhausted is not None:
            return await self._fail(
                session,
                running,
                "BUDGET_EXHAUSTED",
                f"{exhausted.value.lower()} budget exhausted",
                step_id=step_id,
                budget_kind=exhausted,
            )
        running = await self._record_tool_started(
            session,
            running,
            pending.tool_call_id,
            pending.tool_name,
            pending.arguments_digest,
            step_id,
        )
        try:
            observation = await self._interruptible(
                self._tool_runtime.execute(prepared, scope, approved=True),
                running,
                approved_events,
            )
        except _TurnInterrupted as exc:
            if exc.budget_kind is None:
                return await self._cancel(
                    session,
                    running,
                    "operator_cancelled",
                    step_id=step_id,
                )
            return await self._fail(
                session,
                running,
                "BUDGET_EXHAUSTED",
                "wall time budget exhausted",
                step_id=step_id,
                budget_kind=exc.budget_kind,
            )
        running = await self._record_tool_result(
            session,
            running,
            pending.tool_call_id,
            pending.tool_name,
            pending.arguments_digest,
            observation,
            step_id,
        )
        evidence = (
            *evidence,
            ToolEvidence(
                tool_call_id=pending.tool_call_id,
                provider_call_id=pending.provider_call_id,
                step_id=step_id,
                tool_name=pending.tool_name,
                arguments=dict(matching.payload["arguments"]),
                arguments_digest=pending.arguments_digest,
                observation=observation,
                recorded_at=self._clock(),
            ),
        )
        return await self._continue_batch_after_approval(
            session,
            running,
            evidence,
            step_id=step_id,
            step_index=_step_index(matching),
            messages=messages,
            summary=summary,
        )

    async def _continue_batch_after_approval(
        self,
        session: AgentSession,
        turn: AgentTurn,
        evidence: tuple[ToolEvidence, ...],
        *,
        step_id: UUID,
        step_index: int,
        messages: tuple[Message, ...],
        summary: ContextSummary | None,
    ) -> AgentTurn:
        try:
            response = await self._load_model_response_for_step(session, step_id)
        except Exception:
            return await self._fail(
                session,
                turn,
                "CHECKPOINT_INVALID",
                "model output batch is unavailable after approval",
                step_id=step_id,
            )
        restored = _evidence_from_events(
            await list_all_events(self._repository, session.id)
        )
        turn, restored, stopped = await self._continue_model_response(
            session,
            turn,
            response,
            restored,
            _StepContext(step_id=step_id, step_index=step_index),
            allow_tools=True,
        )
        if stopped:
            return turn
        return await self._run_loop(session, turn, messages, restored, summary)

    async def _run_loop(
        self,
        session: AgentSession,
        turn: AgentTurn,
        messages: tuple[Message, ...],
        evidence: tuple[ToolEvidence, ...],
        summary: ContextSummary | None,
    ) -> AgentTurn:
        forced_compaction_reason: str | None = None
        context_was_rebuilt = False
        safe_evidence = cast(  # ty: ignore[redundant-cast]  # pyright: ignore[reportUnnecessaryCast]
            tuple[ToolEvidence, ...],
            evidence,
        )
        available_tools = (
            self._tool_runtime.definitions
            if self._tool_runtime is not None and session.mode is SessionMode.PROJECT
            else ()
        )
        allow_tools = not _is_simple_request(messages, turn.id)
        if not allow_tools:
            available_tools = ()
        while True:
            events = await list_all_events(self._repository, session.id)
            turn = cast(  # ty: ignore[redundant-cast]  # pyright: ignore[reportUnnecessaryCast]
                AgentTurn,
                turn,
            )
            safe_evidence = cast(  # ty: ignore[redundant-cast]  # pyright: ignore[reportUnnecessaryCast]
                tuple[ToolEvidence, ...],
                safe_evidence,
            )
            if self._is_cancelled(turn.id):
                return await self._cancel(
                    session,
                    turn,
                    "operator_cancelled",
                    step_id=_latest_step_id(events, turn.id),
                )
            progress = assess_evidence_progress(
                events,
                turn_id=turn.id,
                limit=turn.budget.no_progress_limit,
            )
            gate_active = progress.reached_gate or any(
                event.type is EventType.PROGRESS_GATE_TRIGGERED
                and event.turn_id == turn.id
                for event in events
            )
            tools = () if gate_active else available_tools
            active_elapsed = _active_elapsed_seconds(events, turn.id, self._clock())
            turn = turn.model_copy(
                update={
                    "budget_usage": turn.budget_usage.model_copy(
                        update={"elapsed_seconds": active_elapsed}
                    )
                }
            )
            exhausted = budget_exhaustion(
                turn.budget,
                turn.budget_usage,
                next_step_index=turn.current_step + 1,
                active_elapsed_seconds=active_elapsed,
            )
            if exhausted is not None:
                return await self._fail(
                    session,
                    turn,
                    "BUDGET_EXHAUSTED",
                    f"{exhausted.value.lower()} budget exhausted",
                    step_id=_latest_step_id(events, turn.id),
                    budget_kind=exhausted,
                )
            capabilities = _provider_capabilities(self._provider)
            usable_context = capabilities.usable_context_tokens
            remaining_total_input = (
                turn.budget.max_total_input_tokens - turn.budget_usage.input_tokens
            )
            if self._context_compactor is not None:
                probe_request = self._context_pipeline.build_from_events(
                    session,
                    events,
                    tools,
                    summary=summary,  # pyright: ignore[reportUnknownArgumentType]
                    max_output_tokens=turn.budget.max_output_tokens,
                )
                should_compact = (
                    forced_compaction_reason is not None
                    or self._context_compactor.should_compact_request(
                        probe_request,
                        usable_context_tokens=usable_context,
                    )
                )
                if should_compact:
                    compaction_payload: dict[str, object] = {
                        "reason": (
                            forced_compaction_reason
                            if forced_compaction_reason is not None
                            else "context_budget"
                        ),
                        "evidence_count": len(
                            safe_evidence  # pyright: ignore[reportUnknownArgumentType]
                        ),
                    }
                    forced_compaction_reason = None
                    turn = await self._record(
                        session,
                        turn,
                        EventType.CONTEXT_COMPACTION_STARTED,
                        compaction_payload,
                    )
                    try:
                        summary = await self._context_compactor.compact(
                            session,
                            events,
                            safe_evidence,  # pyright: ignore[reportUnknownArgumentType]
                            messages=messages,
                        )
                    except Exception:
                        return await self._fail(
                            session,
                            turn,
                            "CONTEXT_COMPACTION_FAILED",
                            "context compaction failed",
                        )
                    safe_evidence = cast(  # ty: ignore[redundant-cast]  # pyright: ignore[reportUnnecessaryCast]
                        tuple[ToolEvidence, ...],
                        safe_evidence[
                            -self._context_compactor.config.keep_recent_evidence :
                        ],
                    )
                    turn = await self._record(
                        session,
                        turn,
                        EventType.CONTEXT_COMPACTED,
                        {
                            "summary_artifact_id": str(summary.summary_artifact_id),
                            "source_event_range": list(summary.source_event_range),
                        },
                        session_updates={
                            "session_context_artifact_id": (summary.summary_artifact_id)
                        },
                    )
                    if self._checkpoint_store is not None:
                        checkpoint = TurnCheckpoint(
                            checkpoint_id=self._id_factory(),
                            session_id=session.id,
                            turn_id=turn.id,
                            version=turn.last_event_sequence,
                            last_event_sequence=turn.last_event_sequence,
                            next_step=turn.current_step,
                            completed_tool_call_ids=tuple(
                                item.tool_call_id for item in safe_evidence
                            ),
                            workspace_ref=session.workspace_ref,
                            context_summary_artifact_id=summary.summary_artifact_id,
                            created_at=self._clock(),
                        )
                        await self._checkpoint_store.save(checkpoint)
                        turn = await self._record(
                            session,
                            turn,
                            EventType.CHECKPOINT_SAVED,
                            {
                                "checkpoint_id": str(checkpoint.checkpoint_id),
                                "last_event_sequence": checkpoint.last_event_sequence,
                            },
                        )
                    context_was_rebuilt = True
            try:
                assembly = self._context_assembler.build(
                    session,
                    events,
                    tools,
                    turn_id=turn.id,
                    capabilities=capabilities,
                    summary=summary,  # pyright: ignore[reportUnknownArgumentType]
                    progress_gate=gate_active,
                    max_output_tokens=turn.budget.max_output_tokens,
                )
            except ContextAssemblyError as exc:
                if "tool group" in str(exc):
                    return await self._fail(
                        session,
                        turn,
                        "TOOL_RESULT_UNCERTAIN",
                        "tool group is incomplete; refusing to continue",
                        step_id=_latest_step_id(events, turn.id),
                    )
                return await self._fail(
                    session,
                    turn,
                    "BUDGET_EXHAUSTED",
                    "context cannot fit within the provider window",
                    step_id=_latest_step_id(events, turn.id),
                    budget_kind=BudgetKind.INPUT_TOKENS,
                )
            request = assembly.request
            if self._context_compactor is not None:
                try:
                    self._context_compactor.ensure_request_fits(
                        request,
                        usable_context,
                    )
                except ContextBudgetExhausted:
                    return await self._fail(
                        session,
                        turn,
                        "BUDGET_EXHAUSTED",
                        "context exceeds input token budget",
                    )
            if estimate_request_tokens(request) > remaining_total_input:
                return await self._fail(
                    session,
                    turn,
                    "BUDGET_EXHAUSTED",
                    "turn input token budget exhausted",
                    budget_kind=BudgetKind.INPUT_TOKENS,
                )
            step, resuming_model = _step_for_iteration(
                events,
                turn_id=turn.id,
                current_step=turn.current_step,
                id_factory=self._id_factory,
            )
            existing_requests = tuple(
                event
                for event in events
                if event.type is EventType.MODEL_REQUESTED
                and event.turn_id == turn.id
                and event.step_id == step.step_id
            )
            request_generation = max(
                (
                    _request_generation(event)
                    for event in existing_requests
                ),
                default=0,
            )
            pending_request = existing_requests[-1] if existing_requests else None
            current_summary_manifest_hash = (
                summary.manifest_hash
                if isinstance(summary, ContextSummary)
                else None
            )
            if (
                resuming_model
                and pending_request is not None
                and _pending_request_context_changed(
                    pending_request,
                    current_summary_manifest_hash,
                )
            ):
                context_was_rebuilt = True
            if not resuming_model or context_was_rebuilt:
                request_generation += 1
                request_reason = (
                    "INITIAL" if request_generation == 1 else "REACTIVE_REBUILD"
                )
                context_was_rebuilt = False
                turn = await self._record(
                    session,
                    turn,
                    EventType.MODEL_REQUESTED,
                    {
                        "step": turn.current_step,
                        "step_index": step.step_index,
                        "request_generation": request_generation,
                        "request_reason": request_reason,
                        "provider": self._provider.name,
                        "model": self._provider.model,
                        "context_manifest": {
                            "schema_version": assembly.manifest.schema_version,
                            "source_event_range": list(
                                assembly.manifest.source_event_range
                            ),
                            "workspace_generation": (
                                assembly.manifest.workspace_generation
                            ),
                            "working_state_version": (
                                assembly.manifest.working_state_version
                            ),
                            "estimated_request_tokens": (
                                assembly.manifest.estimated_request_tokens
                            ),
                            "usable_context_tokens": (
                                assembly.manifest.usable_context_tokens
                            ),
                            "context_window_utilization": (
                                assembly.manifest.context_window_utilization
                            ),
                            "selected_evidence_count": (
                                assembly.manifest.selected_evidence_count
                            ),
                            "omitted_evidence_count": (
                                assembly.manifest.omitted_evidence_count
                            ),
                            "selected_candidate_count": len(
                                assembly.manifest.selected_candidates
                            ),
                            "omitted_candidate_count": len(
                                assembly.manifest.omitted_candidates
                            ),
                            "compaction_level": assembly.manifest.compaction_level,
                            "manifest_hash": assembly.manifest.manifest_hash,
                            "summary_manifest_hash": (
                                current_summary_manifest_hash
                            ),
                        },
                    },
                    step_id=step.step_id,
                )
            if self._is_cancelled(turn.id):
                return await self._cancel(
                    session,
                    turn,
                    "operator_cancelled",
                    step_id=step.step_id,
                )
            try:
                response = normalize_model_response(
                    await self._interruptible(
                    self._provider.decide(request),
                    turn,
                    events,
                    )
                )
            except _TurnInterrupted as exc:
                if exc.budget_kind is None:
                    return await self._cancel(
                        session,
                        turn,
                        "operator_cancelled",
                        step_id=step.step_id,
                    )
                return await self._fail(
                    session,
                    turn,
                    "BUDGET_EXHAUSTED",
                    "wall time budget exhausted",
                    step_id=step.step_id,
                    budget_kind=exc.budget_kind,
                )
            except ModelProviderError as exc:
                if exc.kind is ModelFailureKind.CONTEXT_OVERFLOW:
                    if (
                        request_generation == 1
                        and self._context_compactor is not None
                        and not _tool_effect_in_flight(events, turn.id)
                    ):
                        forced_compaction_reason = "provider_context_overflow"
                        continue
                    return await self._fail(
                        session,
                        turn,
                        "BUDGET_EXHAUSTED",
                        "provider context overflow persisted after one rebuild",
                        step_id=step.step_id,
                        budget_kind=BudgetKind.INPUT_TOKENS,
                    )
                return await self._fail(
                    session,
                    turn,
                    "MODEL_ERROR",
                    "model provider failed",
                    step_id=step.step_id,
                    failure_kind=exc.kind.value,
                    provider_status_code=exc.status_code,
                )
            except Exception:
                return await self._fail(
                    session,
                    turn,
                    "MODEL_ERROR",
                    "model provider failed",
                    step_id=step.step_id,
                )
            if self._is_cancelled(turn.id):
                return await self._cancel(
                    session,
                    turn,
                    "operator_cancelled",
                    step_id=step.step_id,
                )
            model_output_artifact_id: UUID | None = None
            model_output_sha256: str | None = None
            if self._artifact_store is not None:
                content = response.model_dump_json().encode("utf-8")
                expected_sha256 = hashlib.sha256(content).hexdigest()
                try:
                    artifact = await self._artifact_store.put(
                        session_id=session.id,
                        turn_id=turn.id,
                        kind=ArtifactKind.MODEL_OUTPUT,
                        media_type="application/json",
                        content=content,
                    )
                except Exception:
                    return await self._fail(
                        session,
                        turn,
                        "CHECKPOINT_INVALID",
                        "model output artifact could not be persisted",
                        step_id=step.step_id,
                    )
                if artifact.sha256 != expected_sha256:
                    return await self._fail(
                        session,
                        turn,
                        "CHECKPOINT_INVALID",
                        "model output artifact hash is inconsistent",
                        step_id=step.step_id,
                    )
                model_output_artifact_id = artifact.artifact_id
                model_output_sha256 = expected_sha256
            turn = turn.model_copy(
                update={
                    "budget_usage": turn.budget_usage.record_model(
                        input_tokens=response.input_tokens,
                        output_tokens=response.output_tokens,
                        cost=response.cost_usd or Decimal("0"),
                    ),
                    "current_step": turn.current_step + 1,
                    "updated_at": self._clock(),
                }
            )
            turn = await self._record(
                session,
                turn,
                EventType.MODEL_RESPONDED,
                {
                    "step": turn.current_step,
                    "input_tokens": response.input_tokens,
                    "output_tokens": response.output_tokens,
                    "cost_usd": (str(response.cost_usd) if response.cost_usd is not None else None),
                    "step_index": step.step_index,
                    "model_output_artifact_id": (
                        str(model_output_artifact_id)
                        if model_output_artifact_id is not None
                        else None
                    ),
                    "model_output_sha256": model_output_sha256,
                    "finish_reason": response.finish_reason,
                    "tool_call_count": len(response.tool_calls),
                    "primary_failure_kind": response.primary_failure_kind,
                    "primary_status_code": response.primary_status_code,
                },
                step_id=step.step_id,
            )
            exhausted = budget_exhaustion(
                turn.budget,
                turn.budget_usage,
                active_elapsed_seconds=_active_elapsed_seconds(
                    await list_all_events(self._repository, session.id),
                    turn.id,
                    self._clock(),
                ),
            )
            if exhausted is not None:
                return await self._fail(
                    session,
                    turn,
                    "BUDGET_EXHAUSTED",
                    f"{exhausted.value.lower()} budget exhausted",
                    step_id=step.step_id,
                    budget_kind=exhausted,
                )
            if self._is_cancelled(turn.id):
                return await self._cancel(
                    session,
                    turn,
                    "operator_cancelled",
                    step_id=step.step_id,
                )
            turn, safe_evidence, stopped = await self._continue_model_response(
                session,
                turn,
                response,
                safe_evidence,
                step,
                allow_tools=allow_tools,
                progress_gate_active=gate_active,
            )
            if stopped:
                return turn
            updated_events = await list_all_events(self._repository, session.id)
            updated_progress = assess_evidence_progress(
                updated_events,
                turn_id=turn.id,
                limit=turn.budget.no_progress_limit,
            )
            if updated_progress.reached_gate and not any(
                event.type is EventType.PROGRESS_GATE_TRIGGERED
                and event.turn_id == turn.id
                for event in updated_events
            ):
                turn = await self._record(
                    session,
                    turn,
                    EventType.PROGRESS_GATE_TRIGGERED,
                    {
                        "no_novelty_streak": updated_progress.no_novelty_streak,
                        "step_id": str(step.step_id),
                        "latest_novelty": (
                            updated_progress.latest_novelty.model_dump(mode="json")
                        ),
                    },
                    step_id=step.step_id,
                )
            elif post_test_read_only_streak(
                updated_events,
                turn_id=turn.id,
                limit=turn.budget.no_progress_limit,
            ) and not any(
                event.type is EventType.PROGRESS_GATE_TRIGGERED
                and event.turn_id == turn.id
                for event in updated_events
            ):
                turn = await self._record(
                    session,
                    turn,
                    EventType.PROGRESS_GATE_TRIGGERED,
                    {
                        "reason": "tests_passed_read_only_streak",
                        "no_novelty_streak": updated_progress.no_novelty_streak,
                        "step_id": str(step.step_id),
                    },
                    step_id=step.step_id,
                )

    async def _continue_model_response(
        self,
        session: AgentSession,
        turn: AgentTurn,
        response: ModelResponse,
        evidence: tuple[ToolEvidence, ...],
        step: _StepContext,
        *,
        allow_tools: bool,
        progress_gate_active: bool = False,
    ) -> tuple[AgentTurn, tuple[ToolEvidence, ...], bool]:
        if response.tool_calls:
            if progress_gate_active:
                turn = await self._record(
                    session,
                    turn,
                    EventType.DECISION_REJECTED,
                    {
                        "error_code": "NO_PROGRESS",
                        "message": (
                            "progress gate is active; tool calls are unavailable until "
                            "the turn ends"
                        ),
                    },
                    step_id=step.step_id,
                )
                return (
                    await self._fail(
                        session,
                        turn,
                        "NO_PROGRESS",
                        "model continued tool exploration after the progress gate",
                        step_id=step.step_id,
                    ),
                    evidence,
                    True,
                )
            if not allow_tools:
                content = response.text.strip()
                if content:
                    completed = await self._respond(
                        session,
                        turn,
                        RespondDecision(content=content),
                        step,
                    )
                    return completed, evidence, True
                turn = await self._record(
                    session,
                    turn,
                    EventType.DECISION_REJECTED,
                    {
                        "error_code": "TOOL_DENIED",
                        "message": "tools are unavailable for this simple request",
                    },
                    step_id=step.step_id,
                )
                return (
                    await self._fail(
                        session,
                        turn,
                        "TOOL_DENIED",
                        "tools are unavailable for this simple request",
                        step_id=step.step_id,
                    ),
                    evidence,
                    True,
                )
            events = await list_all_events(self._repository, session.id)
            observed_provider_calls = _observed_provider_call_ids(
                events,
                step_id=step.step_id,
            )
            for call in response.tool_calls:
                if call.provider_call_id in observed_provider_calls:
                    continue
                decision = CallToolDecision(
                    tool_name=call.tool_name,
                    arguments=call.arguments,
                    reason=f"Model requested {call.tool_name}",
                    provider_call_id=call.provider_call_id,
                )
                turn, evidence, stopped = await self._call_tool(
                    session,
                    turn,
                    decision,
                    evidence,
                    step,
                )
                if stopped:
                    return turn, evidence, True
            return turn, evidence, False
        content = response.text.strip()
        if not content:
            turn = await self._record(
                session,
                turn,
                EventType.DECISION_REJECTED,
                {
                    "error_code": "ACTION_INVALID",
                    "message": "model response contained no text or tool calls",
                },
                step_id=step.step_id,
            )
            return (
                await self._fail(
                    session,
                    turn,
                    "ACTION_INVALID",
                    "model response contained no content",
                    step_id=step.step_id,
                ),
                evidence,
                True,
            )
        completed = await self._respond(
            session,
            turn,
            RespondDecision(content=content),
            step,
        )
        return completed, evidence, True

    async def _load_model_response_for_step(
        self,
        session: AgentSession,
        step_id: UUID,
    ) -> ModelResponse:
        if self._artifact_store is None:
            raise ValueError("model output artifact store is unavailable")
        events = await list_all_events(self._repository, session.id)
        response_event = next(
            (
                event
                for event in reversed(events)
                if event.step_id == step_id
                and event.type is EventType.MODEL_RESPONDED
            ),
            None,
        )
        if response_event is None:
            raise ValueError("model response event is unavailable")
        artifact_value = response_event.payload.get("model_output_artifact_id")
        if not isinstance(artifact_value, str):
            raise ValueError("model output artifact reference is unavailable")
        artifact_id = UUID(artifact_value)
        artifact = next(
            (
                item
                for item in await self._artifact_store.list(session.id)
                if item.artifact_id == artifact_id
                and item.kind is ArtifactKind.MODEL_OUTPUT
            ),
            None,
        )
        if artifact is None:
            raise ValueError("model output artifact is unavailable")
        return _decode_model_output(await self._artifact_store.get(artifact))

    async def _call_tool(
        self,
        session: AgentSession,
        turn: AgentTurn,
        decision: CallToolDecision,
        evidence: tuple[ToolEvidence, ...],
        step: _StepContext,
    ) -> tuple[AgentTurn, tuple[ToolEvidence, ...], bool]:
        tool_call_id = self._id_factory()
        if self._tool_runtime is None or session.mode is not SessionMode.PROJECT:
            digest = arguments_digest(decision.arguments)
            turn = await self._record(
                session,
                turn,
                EventType.DECISION_RECORDED,
                {
                    "decision_type": decision.type,
                    "tool_call_id": str(tool_call_id),
                    "provider_call_id": decision.provider_call_id,
                    "tool_name": decision.tool_name,
                    "arguments_digest": digest,
                    "arguments": decision.arguments,
                    "arguments_preview": {},
                    "reason": decision.reason,
                },
                step_id=step.step_id,
            )
            turn = await self._record(
                session,
                turn,
                EventType.POLICY_DECIDED,
                {
                    "tool_call_id": str(tool_call_id),
                    "tool_name": decision.tool_name,
                    "tool_risk": "READ",
                    "decision": "DENY",
                    "reason_code": "TOOL_DENIED",
                },
                step_id=step.step_id,
            )
            observation = Observation(
                status=ToolCallStatus.DENIED,
                summary="chat sessions cannot use repository tools",
                error_code=ErrorCode.TOOL_DENIED,
            )
            turn = await self._record_observation(
                session,
                turn,
                tool_call_id,
                decision.tool_name,
                digest,
                observation,
                step.step_id,
            )
            return (
                turn,
                (
                    *evidence,
                    ToolEvidence(
                        tool_call_id=tool_call_id,
                        provider_call_id=decision.provider_call_id,
                        step_id=step.step_id,
                        tool_name=decision.tool_name,
                        arguments=decision.arguments,
                        arguments_digest=digest,
                        observation=observation,
                        recorded_at=self._clock(),
                    ),
                ),
                False,
            )
        scope = ToolExecutionScope(
            session_id=session.id,
            turn_id=turn.id,
            tool_call_id=tool_call_id,
            workspace_ref=session.workspace_ref,
            allowed_paths=session.allowed_paths,
            test_command=session.test_command,
        )
        prepared = self._tool_runtime.prepare(decision, scope)
        turn = await self._record(
            session,
            turn,
            EventType.DECISION_RECORDED,
            {
                "decision_type": decision.type,
                "tool_call_id": str(tool_call_id),
                "tool_name": decision.tool_name,
                "arguments_digest": prepared.arguments_digest,
                "arguments": decision.arguments,
                "arguments_preview": prepared.arguments_preview,
                "reason": decision.reason,
                "provider_call_id": decision.provider_call_id,
            },
            step_id=step.step_id,
        )
        turn = await self._record(
            session,
            turn,
            EventType.POLICY_DECIDED,
            {
                "tool_call_id": str(tool_call_id),
                "tool_name": decision.tool_name,
                "tool_risk": prepared.risk.value,
                "decision": prepared.decision.value,
                "reason_code": (
                    prepared.error_code.value
                    if prepared.error_code is not None
                    else prepared.decision.value
                ),
            },
            step_id=step.step_id,
        )
        current_events = await list_all_events(self._repository, session.id)
        workspace_generation = EvidenceLedger.from_events(
            current_events
        ).workspace_generation
        reusable = find_reusable_evidence(
            current_events,
            tool_name=decision.tool_name,
            arguments=prepared.arguments,
            workspace_generation=workspace_generation,
        )
        if reusable is not None:
            turn = await self._record(
                session,
                turn,
                EventType.TOOL_INTENT_DEDUPLICATED,
                {
                    "tool_call_id": str(tool_call_id),
                    "tool_name": decision.tool_name,
                    "intent_key": reusable.intent.intent_key,
                    "existing_evidence_id": str(reusable.evidence_id),
                    "workspace_generation": workspace_generation,
                },
                step_id=step.step_id,
            )
            observation = _duplicate_observation(reusable)
            turn = await self._record_tool_result(
                session,
                turn,
                tool_call_id,
                decision.tool_name,
                prepared.arguments_digest,
                observation,
                step.step_id,
                terminal_type=EventType.TOOL_FINISHED,
            )
            return (
                turn,
                (
                    *evidence,
                    ToolEvidence(
                        tool_call_id=tool_call_id,
                        provider_call_id=decision.provider_call_id,
                        step_id=step.step_id,
                        tool_name=decision.tool_name,
                        arguments=decision.arguments,
                        arguments_digest=prepared.arguments_digest,
                        observation=observation,
                        recorded_at=self._clock(),
                    ),
                ),
                False,
            )
        if prepared.decision is not PolicyDecision.ALLOW:
            if prepared.decision is PolicyDecision.ASK:
                approval_id = self._id_factory()
                pending = PendingApproval(
                    approval_id=approval_id,
                    tool_call_id=tool_call_id,
                    provider_call_id=decision.provider_call_id,
                    tool_name=decision.tool_name,
                    arguments_digest=prepared.arguments_digest,
                    arguments_preview=prepared.arguments_preview,
                    reason=decision.reason,
                    requested_at=self._clock(),
                )
                waiting = transition_turn(
                    turn,
                    TurnStatus.WAITING_APPROVAL,
                    at=self._clock(),
                    expected_version=turn.version,
                    pending_approval=pending,
                )
                waiting = await self._record(
                    session,
                    waiting,
                    EventType.APPROVAL_REQUESTED,
                    {
                        "approval_request_id": str(approval_id),
                        "tool_call_id": str(tool_call_id),
                        "tool_name": decision.tool_name,
                        "arguments_digest": prepared.arguments_digest,
                        "arguments_preview": prepared.arguments_preview,
                        "reason": decision.reason,
                        "provider_call_id": decision.provider_call_id,
                    },
                    step_id=step.step_id,
                )
                if self._checkpoint_store is not None:
                    checkpoint = TurnCheckpoint(
                        checkpoint_id=self._id_factory(),
                        session_id=session.id,
                        turn_id=turn.id,
                        version=waiting.last_event_sequence,
                        last_event_sequence=waiting.last_event_sequence,
                        next_step=waiting.current_step,
                        completed_tool_call_ids=tuple(item.tool_call_id for item in evidence),
                        workspace_ref=session.workspace_ref,
                        pending_approval=pending,
                        created_at=self._clock(),
                    )
                    await self._checkpoint_store.save(checkpoint)
                    waiting = await self._record(
                        session,
                        waiting,
                        EventType.CHECKPOINT_SAVED,
                        {
                            "checkpoint_id": str(checkpoint.checkpoint_id),
                            "last_event_sequence": checkpoint.last_event_sequence,
                        },
                        step_id=step.step_id,
                    )
                return waiting, evidence, True
            observation = Observation(
                status=ToolCallStatus.DENIED,
                summary=prepared.reason,
                error_code=prepared.error_code,
            )
            turn = await self._record_observation(
                session,
                turn,
                tool_call_id,
                decision.tool_name,
                prepared.arguments_digest,
                observation,
                step.step_id,
            )
            return (
                turn,
                (
                    *evidence,
                    ToolEvidence(
                        tool_call_id=tool_call_id,
                        provider_call_id=decision.provider_call_id,
                        step_id=step.step_id,
                        tool_name=decision.tool_name,
                        arguments=decision.arguments,
                        arguments_digest=prepared.arguments_digest,
                        observation=observation,
                        recorded_at=self._clock(),
                    ),
                ),
                False,
            )

        tool_events = await list_all_events(self._repository, session.id)
        exhausted = budget_exhaustion(
            turn.budget,
            turn.budget_usage,
            starting_tool_call=True,
            active_elapsed_seconds=_active_elapsed_seconds(
                tool_events,
                turn.id,
                self._clock(),
            ),
        )
        if exhausted is not None:
            return (
                await self._fail(
                    session,
                    turn,
                    "BUDGET_EXHAUSTED",
                    f"{exhausted.value.lower()} budget exhausted",
                    step_id=step.step_id,
                    budget_kind=exhausted,
                ),
                evidence,
                True,
            )
        turn = await self._record_tool_started(
            session,
            turn,
            tool_call_id,
            decision.tool_name,
            prepared.arguments_digest,
            step.step_id,
        )
        if decision.tool_name == "search_repository":
            turn = await self._record(
                session,
                turn,
                EventType.REPOSITORY_INDEX_STARTED,
                {
                    "tool_call_id": str(tool_call_id),
                    "arguments_digest": prepared.arguments_digest,
                },
                step_id=step.step_id,
            )
        try:
            observation = await self._interruptible(
                self._tool_runtime.execute(prepared, scope),
                turn,
                tool_events,
            )
        except _TurnInterrupted as exc:
            if exc.budget_kind is None:
                return (
                    await self._cancel(
                        session,
                        turn,
                        "operator_cancelled",
                        step_id=step.step_id,
                    ),
                    evidence,
                    True,
                )
            return (
                await self._fail(
                    session,
                    turn,
                    "BUDGET_EXHAUSTED",
                    "wall time budget exhausted",
                    step_id=step.step_id,
                    budget_kind=exc.budget_kind,
                ),
                evidence,
                True,
            )
        terminal_type = (
            EventType.TOOL_FINISHED
            if observation.status is ToolCallStatus.SUCCEEDED
            else EventType.TOOL_FAILED
        )
        turn = await self._record_tool_result(
            session,
            turn,
            tool_call_id,
            decision.tool_name,
            prepared.arguments_digest,
            observation,
            step.step_id,
            terminal_type=terminal_type,
        )
        if decision.tool_name == "search_repository":
            if observation.status is ToolCallStatus.SUCCEEDED:
                data = observation.structured_data
                turn = await self._record(
                    session,
                    turn,
                    EventType.REPOSITORY_INDEX_READY,
                    {
                        "tool_call_id": str(tool_call_id),
                        "index_id": data.get("index_id", ""),
                        "file_count": data.get("index_file_count", 0),
                        "chunk_count": data.get("index_chunk_count", 0),
                        "decision": data.get("index_decision", ""),
                    },
                    step_id=step.step_id,
                )
                degraded = data.get("degraded") is True
                turn = await self._record(
                    session,
                    turn,
                    EventType.REPOSITORY_SEARCH_PERFORMED,
                    {
                        "tool_call_id": str(tool_call_id),
                        "index_id": data.get("index_id", ""),
                        "strategy": data.get("strategy", ""),
                        "degraded": degraded,
                        "no_result": data.get("no_result") is True,
                        "missing_channels": data.get("missing_channels", []),
                        "candidate_counts": data.get("candidate_counts", {}),
                        "hit_count": len(data.get("hits", ())),
                        "invalid_reference_count": data.get(
                            "invalid_reference_count",
                            0,
                        ),
                        "duration_ms": observation.duration_ms,
                        "artifact_refs": [str(value) for value in observation.artifact_refs],
                    },
                    step_id=step.step_id,
                )
                if degraded:
                    turn = await self._record(
                        session,
                        turn,
                        EventType.REPOSITORY_SEARCH_DEGRADED,
                        {
                            "tool_call_id": str(tool_call_id),
                            "index_id": data.get("index_id", ""),
                            "missing_channels": data.get("missing_channels", []),
                        },
                        step_id=step.step_id,
                    )
            else:
                turn = await self._record(
                    session,
                    turn,
                    EventType.REPOSITORY_INDEX_FAILED,
                    {
                        "tool_call_id": str(tool_call_id),
                        "error_code": (
                            observation.error_code.value
                            if observation.error_code is not None
                            else "REPOSITORY_SEARCH_FAILED"
                        ),
                    },
                    step_id=step.step_id,
                )
        item = ToolEvidence(
            tool_call_id=tool_call_id,
            provider_call_id=decision.provider_call_id,
            step_id=step.step_id,
            tool_name=decision.tool_name,
            arguments=decision.arguments,
            arguments_digest=prepared.arguments_digest,
            observation=observation,
            recorded_at=self._clock(),
        )
        return turn, (*evidence, item), turn.status is TurnStatus.FAILED

    async def _respond(
        self,
        session: AgentSession,
        turn: AgentTurn,
        decision: RespondDecision,
        step: _StepContext,
    ) -> AgentTurn:
        turn = await self._record(
            session,
            turn,
            EventType.DECISION_RECORDED,
            {"decision_type": decision.type},
            step_id=step.step_id,
        )
        assistant = AssistantMessage(
            message_id=self._id_factory(),
            session_id=session.id,
            turn_id=turn.id,
            content=decision.content,
            event_sequence=await self._next_sequence(session.id),
            created_at=self._clock(),
        )
        turn = await self._record(
            session,
            turn,
            EventType.ASSISTANT_MESSAGE_RECORDED,
            {
                "message_id": str(assistant.message_id),
                "content": assistant.content,
            },
            message=assistant,
            step_id=step.step_id,
        )
        completed_at = self._clock()
        completed = transition_turn(
            turn,
            TurnStatus.COMPLETED,
            at=completed_at,
            expected_version=turn.version,
            outcome=TurnOutcome(summary=decision.content),
        )
        completed = completed.model_copy(
            update={"last_event_sequence": await self._next_sequence(session.id)}
        )
        current_session = await self._require_session(session.id)
        updated_session = current_session.model_copy(
            update={
                "active_turn_id": None,
                "last_event_sequence": completed.last_event_sequence,
                "updated_at": completed_at,
            }
        )
        event = SessionEvent(
            event_id=self._id_factory(),
            session_id=session.id,
            turn_id=turn.id,
            sequence=completed.last_event_sequence,
            step_id=step.step_id,
            type=EventType.TURN_COMPLETED,
            created_at=completed_at,
            payload={
                "summary": decision.content,
                "test_status": "UNKNOWN",
            },
        )
        await self._repository.apply_event(
            event,
            expected_sequence=current_session.last_event_sequence,
            session=updated_session,
            turn=completed,
        )
        return completed

    async def _record_tool_started(
        self,
        session: AgentSession,
        turn: AgentTurn,
        tool_call_id: UUID,
        tool_name: str,
        digest: str,
        step_id: UUID,
    ) -> AgentTurn:
        turn = turn.model_copy(
            update={
                "tool_call_count": turn.tool_call_count + 1,
                "budget_usage": turn.budget_usage.model_copy(
                    update={
                        "tool_calls_started": turn.budget_usage.tool_calls_started + 1
                    }
                ),
            }
        )
        return await self._record(
            session,
            turn,
            EventType.TOOL_STARTED,
            {
                "tool_call_id": str(tool_call_id),
                "tool_name": tool_name,
                "arguments_digest": digest,
            },
            step_id=step_id,
        )

    async def _record_observation(
        self,
        session: AgentSession,
        turn: AgentTurn,
        tool_call_id: UUID,
        tool_name: str,
        digest: str,
        observation: Observation,
        step_id: UUID,
    ) -> AgentTurn:
        if observation.status in {
            ToolCallStatus.SUCCEEDED,
            ToolCallStatus.FAILED,
            ToolCallStatus.UNCERTAIN,
        } and observation.structured_data.get("status") != "DUPLICATE_REUSED":
            turn = turn.model_copy(
                update={
                    "budget_usage": turn.budget_usage.model_copy(
                        update={
                            "tool_calls_completed": (
                                turn.budget_usage.tool_calls_completed + 1
                            )
                        }
                    )
                }
            )
        return await self._record(
            session,
            turn,
            EventType.OBSERVATION_RECORDED,
            {
                "tool_call_id": str(tool_call_id),
                "tool_name": tool_name,
                "arguments_digest": digest,
                "observation": observation.model_dump(mode="json"),
            },
            step_id=step_id,
        )

    async def _record_tool_result(
        self,
        session: AgentSession,
        turn: AgentTurn,
        tool_call_id: UUID,
        tool_name: str,
        digest: str,
        observation: Observation,
        step_id: UUID,
        *,
        terminal_type: EventType | None = None,
    ) -> AgentTurn:
        selected_type = terminal_type or (
            EventType.TOOL_FINISHED
            if observation.status is ToolCallStatus.SUCCEEDED
            else EventType.TOOL_FAILED
        )
        turn = await self._record(
            session,
            turn,
            selected_type,
            {
                "tool_call_id": str(tool_call_id),
                "tool_name": tool_name,
                "observation": observation.model_dump(mode="json"),
                "duration_ms": observation.duration_ms,
            },
            step_id=step_id,
        )
        turn = await self._record_observation(
            session,
            turn,
            tool_call_id,
            tool_name,
            digest,
            observation,
            step_id,
        )
        if self._checkpoint_store is not None:
            checkpoint = TurnCheckpoint(
                checkpoint_id=self._id_factory(),
                session_id=session.id,
                turn_id=turn.id,
                version=turn.last_event_sequence,
                last_event_sequence=turn.last_event_sequence,
                next_step=turn.current_step,
                completed_tool_call_ids=(tool_call_id,),
                workspace_ref=session.workspace_ref,
                created_at=self._clock(),
            )
            await self._checkpoint_store.save(checkpoint)
            turn = await self._record(
                session,
                turn,
                EventType.CHECKPOINT_SAVED,
                {
                    "checkpoint_id": str(checkpoint.checkpoint_id),
                    "last_event_sequence": checkpoint.last_event_sequence,
                },
                step_id=step_id,
            )
        return turn

    async def _record(
        self,
        session: AgentSession,
        turn: AgentTurn,
        event_type: EventType,
        payload: dict[str, object],
        *,
        message: AssistantMessage | None = None,
        step_id: UUID | None = None,
        session_updates: dict[str, object] | None = None,
    ) -> AgentTurn:
        current_session = await self._require_session(session.id)
        now = self._clock()
        sequence = current_session.last_event_sequence + 1
        updated_session = current_session.model_copy(
            update={
                "last_event_sequence": sequence,
                "updated_at": now,
                **(session_updates or {}),
            }
        )
        updated_turn = turn.model_copy(
            update={
                "last_event_sequence": sequence,
                "updated_at": now,
            }
        )
        event = SessionEvent(
            event_id=self._id_factory(),
            session_id=session.id,
            turn_id=turn.id,
            step_id=step_id,
            sequence=sequence,
            type=event_type,
            created_at=now,
            payload=payload,
        )
        await self._repository.apply_event(
            event,
            expected_sequence=current_session.last_event_sequence,
            session=updated_session,
            turn=updated_turn,
            message=message,
        )
        return updated_turn

    async def _interruptible(
        self,
        operation: Awaitable[T],
        turn: AgentTurn,
        events: tuple[SessionEvent, ...],
    ) -> T:
        remaining = turn.budget.max_wall_time_seconds - _active_elapsed_seconds(
            events,
            turn.id,
            self._clock(),
        )
        if remaining <= 0:
            raise _TurnInterrupted(BudgetKind.WALL_TIME)
        operation_task = asyncio.ensure_future(operation)
        cancel_task = asyncio.ensure_future(self._wait_for_cancel(turn.id))
        tasks = (
            cast(asyncio.Future[object], operation_task),
            cast(asyncio.Future[object], cancel_task),
        )
        try:
            done, _ = await asyncio.wait(
                tasks,
                timeout=remaining,
                return_when=asyncio.FIRST_COMPLETED,
            )
            if not done:
                raise _TurnInterrupted(BudgetKind.WALL_TIME)
            if cancel_task in done and operation_task not in done:
                raise _TurnInterrupted()
            return operation_task.result()
        finally:
            for task in (operation_task, cancel_task):
                if not task.done():
                    task.cancel()
            await asyncio.gather(operation_task, cancel_task, return_exceptions=True)

    async def _fail(
        self,
        session: AgentSession,
        turn: AgentTurn,
        failure_code: str,
        summary: str,
        *,
        step_id: UUID | None = None,
        budget_kind: BudgetKind | None = None,
        failure_kind: str | None = None,
        provider_status_code: int | None = None,
    ) -> AgentTurn:
        current_session = await self._require_session(session.id)
        now = self._clock()
        failed = transition_turn(
            turn,
            TurnStatus.FAILED,
            at=now,
            expected_version=turn.version,
            failure_code=failure_code,
        )
        sequence = current_session.last_event_sequence + 1
        failed = failed.model_copy(update={"last_event_sequence": sequence})
        updated_session = current_session.model_copy(
            update={
                "active_turn_id": None,
                "last_event_sequence": sequence,
                "updated_at": now,
            }
        )
        event = SessionEvent(
            event_id=self._id_factory(),
            session_id=session.id,
            turn_id=turn.id,
            step_id=step_id,
            sequence=sequence,
            type=EventType.TURN_FAILED,
            created_at=now,
            payload={
                "error_code": failure_code,
                "summary": summary,
                **(
                    {"budget_kind": budget_kind.value}
                    if budget_kind is not None
                    else {}
                ),
                **(
                    {"failure_kind": failure_kind}
                    if failure_kind is not None
                    else {}
                ),
                **(
                    {"status_code": provider_status_code}
                    if provider_status_code is not None
                    else {}
                ),
            },
        )
        await self._repository.apply_event(
            event,
            expected_sequence=current_session.last_event_sequence,
            session=updated_session,
            turn=failed,
        )
        return failed

    async def _cancel(
        self,
        session: AgentSession,
        turn: AgentTurn,
        reason: str,
        *,
        step_id: UUID | None = None,
    ) -> AgentTurn:
        current_session = await self._require_session(session.id)
        now = self._clock()
        cancelled = transition_turn(
            turn,
            TurnStatus.CANCELLED,
            at=now,
            expected_version=turn.version,
        )
        sequence = current_session.last_event_sequence + 1
        cancelled = cancelled.model_copy(update={"last_event_sequence": sequence})
        updated_session = current_session.model_copy(
            update={
                "active_turn_id": None,
                "last_event_sequence": sequence,
                "updated_at": now,
            }
        )
        event = SessionEvent(
            event_id=self._id_factory(),
            session_id=session.id,
            turn_id=turn.id,
            step_id=step_id,
            sequence=sequence,
            type=EventType.TURN_CANCELLED,
            created_at=now,
            payload={"reason": reason, "cancelled_by": "operator"},
        )
        await self._repository.apply_event(
            event,
            expected_sequence=current_session.last_event_sequence,
            session=updated_session,
            turn=cancelled,
        )
        return cancelled

    async def _next_sequence(self, session_id: UUID) -> int:
        session = await self._require_session(session_id)
        return session.last_event_sequence + 1

    async def _require_session(self, session_id: UUID) -> AgentSession:
        session = await self._repository.get_session(session_id)
        if session is None:
            raise SessionNotFound("session was not found")
        return session


def _evidence_from_events(events: tuple[SessionEvent, ...]) -> tuple[ToolEvidence, ...]:
    evidence: list[ToolEvidence] = []
    decisions: dict[str, SessionEvent] = {}
    for event in events:
        if event.type is not EventType.DECISION_RECORDED:
            continue
        tool_call_id = event.payload.get("tool_call_id")
        if isinstance(tool_call_id, str):
            decisions[tool_call_id] = event
    for event in events:
        if event.type is not EventType.OBSERVATION_RECORDED:
            continue
        payload = event.payload
        try:
            observation = Observation.model_validate(payload["observation"])
            tool_call_id = str(payload["tool_call_id"])
            decision = decisions.get(tool_call_id)
            provider_call_id = (
                decision.payload.get("provider_call_id")
                if decision is not None
                else None
            )
            arguments = (
                decision.payload.get("arguments")
                if decision is not None
                else None
            )
            evidence.append(
                ToolEvidence(
                    tool_call_id=UUID(tool_call_id),
                    provider_call_id=(
                        provider_call_id if isinstance(provider_call_id, str) else None
                    ),
                    step_id=event.step_id,
                    tool_name=str(payload["tool_name"]),
                    arguments=(
                        dict(cast(dict[str, Any], arguments))
                        if isinstance(arguments, dict)
                        else {}
                    ),
                    arguments_digest=str(payload["arguments_digest"]),
                    observation=observation,
                    recorded_at=event.created_at,
                )
            )
        except KeyError, ValueError, ValidationError:
            continue
    return tuple(evidence)


def _duplicate_observation(reusable: ReusableEvidence) -> Observation:
    model_view = {
        **reusable.model_view,
        "status": "DUPLICATE_REUSED",
        "existing_evidence_id": str(reusable.evidence_id),
    }
    return Observation(
        status=ToolCallStatus.SUCCEEDED,
        summary="相同 Tool Intent 已执行且 Workspace 未变化，已复用现有 Evidence",
        structured_data={
            "status": "DUPLICATE_REUSED",
            "existing_evidence_id": str(reusable.evidence_id),
            "intent_key": reusable.intent.intent_key,
            "reused_summary": reusable.summary,
            "key_facts": list(reusable.key_facts),
            "file_refs": list(reusable.file_refs),
            "result_fingerprint": reusable.result_fingerprint,
        },
        model_view=model_view,
        artifact_refs=reusable.artifact_refs,
        made_progress=False,
    )


def _provider_capabilities(provider: ModelProvider) -> ProviderCapabilities:
    value = getattr(provider, "capabilities", None)
    return value if isinstance(value, ProviderCapabilities) else ProviderCapabilities()


def _decode_model_output(content: bytes) -> ModelResponse:
    raw = content.decode("utf-8")
    try:
        return normalize_model_response(ModelResponse.model_validate_json(raw))
    except (ValidationError, ValueError):
        return normalize_model_response(
            ModelResponse(
                content=raw,
                input_tokens=0,
                output_tokens=0,
            )
        )


def _is_simple_request(messages: tuple[Message, ...], turn_id: UUID) -> bool:
    content = next(
        (
            message.content
            for message in reversed(messages)
            if message.role.value == "USER" and message.turn_id == turn_id
        ),
        None,
    )
    if not content:
        return False
    normalized = " ".join(content.strip().split())
    return len(normalized) <= 40 and bool(_SIMPLE_REQUEST_PATTERN.fullmatch(normalized))


def _observed_provider_call_ids(
    events: tuple[SessionEvent, ...],
    *,
    step_id: UUID,
) -> set[str]:
    provider_by_internal: dict[str, str] = {}
    observed_internal: set[str] = set()
    for event in events:
        tool_call_id = event.payload.get("tool_call_id")
        if event.step_id != step_id or not isinstance(tool_call_id, str):
            continue
        if event.type is EventType.DECISION_RECORDED:
            provider_call_id = event.payload.get("provider_call_id")
            if isinstance(provider_call_id, str):
                provider_by_internal[tool_call_id] = provider_call_id
        elif event.type is EventType.OBSERVATION_RECORDED:
            observed_internal.add(tool_call_id)
    return {
        provider_by_internal[internal_id]
        for internal_id in observed_internal
        if internal_id in provider_by_internal
    }


def _approval_decision(
    events: tuple[SessionEvent, ...],
    tool_call_id: UUID,
) -> SessionEvent | None:
    return next(
        (
            event
            for event in reversed(events)
            if event.type is EventType.DECISION_RECORDED
            and event.payload.get("tool_call_id") == str(tool_call_id)
        ),
        None,
    )


def _tool_was_started(events: tuple[SessionEvent, ...], tool_call_id: UUID) -> bool:
    terminal = False
    started = False
    for event in events:
        if event.payload.get("tool_call_id") != str(tool_call_id):
            continue
        if event.type is EventType.TOOL_STARTED:
            started = True
        if event.type in {
            EventType.TOOL_FINISHED,
            EventType.TOOL_FAILED,
            EventType.OBSERVATION_RECORDED,
        }:
            terminal = True
    return started and not terminal


def _unanswered_model_request(
    events: tuple[SessionEvent, ...],
    *,
    turn_id: UUID,
) -> SessionEvent | None:
    answered = {
        event.step_id
        for event in events
        if event.type is EventType.MODEL_RESPONDED
        and event.step_id is not None
    }
    return next(
        (
            event
            for event in reversed(events)
            if event.turn_id == turn_id
            and event.type is EventType.MODEL_REQUESTED
            and event.step_id is not None
            and event.step_id not in answered
        ),
        None,
    )


def _request_generation(event: SessionEvent) -> int:
    value = event.payload.get("request_generation")
    return value if isinstance(value, int) and value > 0 else 1


def _pending_request_context_changed(
    event: SessionEvent,
    current_summary_manifest_hash: str | None,
) -> bool:
    manifest = event.payload.get("context_manifest")
    pending_summary_hash = (
        cast(dict[str, Any], manifest).get("summary_manifest_hash")
        if isinstance(manifest, dict)
        else None
    )
    return bool(pending_summary_hash != current_summary_manifest_hash)


def _tool_effect_in_flight(
    events: tuple[SessionEvent, ...],
    turn_id: UUID,
) -> bool:
    started = {
        str(event.payload.get("tool_call_id"))
        for event in events
        if event.turn_id == turn_id
        and event.type is EventType.TOOL_STARTED
        and isinstance(event.payload.get("tool_call_id"), str)
    }
    observed = {
        str(event.payload.get("tool_call_id"))
        for event in events
        if event.turn_id == turn_id
        and event.type is EventType.OBSERVATION_RECORDED
        and isinstance(event.payload.get("tool_call_id"), str)
    }
    return bool(started - observed)


def _step_for_iteration(
    events: tuple[SessionEvent, ...],
    *,
    turn_id: UUID,
    current_step: int,
    id_factory: Callable[[], UUID],
) -> tuple[_StepContext, bool]:
    pending_request = _unanswered_model_request(events, turn_id=turn_id)
    if pending_request is not None and pending_request.step_id is not None:
        return (
            _StepContext(
                step_id=pending_request.step_id,
                step_index=_step_index(pending_request),
            ),
            True,
        )
    return (
        _StepContext(
            step_id=id_factory(),
            step_index=current_step + 1,
        ),
        False,
    )


def _step_index(event: SessionEvent) -> int:
    value = event.payload.get("step_index")
    return value if isinstance(value, int) and value > 0 else 1


def _latest_step_id(
    events: tuple[SessionEvent, ...],
    turn_id: UUID,
) -> UUID | None:
    for event in reversed(events):
        if event.turn_id == turn_id and event.step_id is not None:
            return event.step_id
    return None


def _active_elapsed_seconds(
    events: tuple[SessionEvent, ...],
    turn_id: UUID,
    now: datetime,
) -> int:
    active_since: datetime | None = None
    elapsed_seconds = 0.0
    for event in events:
        if event.turn_id != turn_id:
            continue
        if event.type is EventType.TURN_STARTED:
            active_since = event.created_at
        elif event.type is EventType.APPROVAL_REQUESTED and active_since is not None:
            elapsed_seconds += (event.created_at - active_since).total_seconds()
            active_since = None
        elif event.type in {EventType.APPROVAL_GRANTED, EventType.APPROVAL_DENIED}:
            active_since = event.created_at
        elif event.type in {
            EventType.TURN_COMPLETED,
            EventType.TURN_FAILED,
            EventType.TURN_CANCELLED,
        } and active_since is not None:
            elapsed_seconds += (event.created_at - active_since).total_seconds()
            active_since = None
    if active_since is not None:
        elapsed_seconds += (now - active_since).total_seconds()
    return max(0, int(elapsed_seconds))


def _never_cancelled(turn_id: UUID) -> bool:
    _ = turn_id
    return False


async def _never_cancelled_async(turn_id: UUID) -> None:
    _ = turn_id
    await asyncio.Event().wait()
