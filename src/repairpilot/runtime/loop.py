from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from uuid import UUID

from repairpilot.domain.actions import FinishAction, RequestApprovalAction
from repairpilot.domain.budgets import BudgetDelta, BudgetUsage, add_budget_usage
from repairpilot.domain.checkpoint import Checkpoint
from repairpilot.domain.enums import (
    AcceptanceKind,
    ApprovalDecision,
    EventType,
    PolicyDecision,
    RunStatus,
    TestStatus,
    ToolCallStatus,
    WorkspaceState,
)
from repairpilot.domain.errors import ErrorCode, InvalidTransition
from repairpilot.domain.events import (
    ActionParsedPayload,
    ActionRejectedPayload,
    ApprovalRequestedPayload,
    CheckpointSavedPayload,
    ContextCompactedPayload,
    ContextCompactionStartedPayload,
    EmptyPayload,
    ModelRequestedPayload,
    ModelRespondedPayload,
    ObservationRecordedPayload,
    PolicyDecidedPayload,
    RunCancelledPayload,
    RunCompletedPayload,
    RunCreatedPayload,
    RunFailedPayload,
    ToolFailedPayload,
    ToolFinishedPayload,
    ToolStartedPayload,
)
from repairpilot.domain.run import (
    AgentRun,
    ApprovalRequest,
    RunOutcome,
    record_no_progress,
    record_progress,
    transition_run,
)
from repairpilot.domain.tooling import Observation, arguments_digest
from repairpilot.ports.event_store import EventStore
from repairpilot.ports.model_provider import ModelProvider
from repairpilot.runtime.action_parser import ActionParseError, ActionParser
from repairpilot.runtime.cancellation import CancellationSignal
from repairpilot.runtime.context_builder import ContextBuilder
from repairpilot.runtime.context_compactor import ContextCompactor
from repairpilot.runtime.context_models import (
    ContextSummary,
    ContextToolRecord,
    SummaryWriter,
)
from repairpilot.runtime.context_policy import ContextCompactionPolicy
from repairpilot.runtime.event_journal import EventJournal
from repairpilot.runtime.loop_state import CheckpointWriter, LoopState
from repairpilot.runtime.stop_policy import LoopStop, StopPolicy
from repairpilot.runtime.token_estimator import TokenEstimator
from repairpilot.runtime.tooling import CompletionValidator
from repairpilot.runtime.tools.registry import ToolExecutionFailure, ToolRegistry


def _elapsed_usage(
    usage: BudgetUsage,
    *,
    now: datetime,
    started_at: datetime,
) -> BudgetUsage:
    elapsed = max(usage.elapsed_seconds, int((now - started_at).total_seconds()))
    return usage.model_copy(update={"elapsed_seconds": max(0, elapsed)})


def _with_runtime_projection(
    run: AgentRun,
    *,
    usage: BudgetUsage,
    last_event_sequence: int,
) -> AgentRun:
    return run.model_copy(
        update={
            "budget_usage": usage,
            "last_event_sequence": last_event_sequence,
        }
    )


@dataclass(frozen=True, slots=True)
class _ApprovalContinuationResult:
    run: AgentRun
    usage: BudgetUsage
    observations: tuple[Observation, ...]
    records: tuple[ContextToolRecord, ...]
    completed_tool_call_ids: set[UUID]
    last_test_status: TestStatus
    terminal: AgentRun | None = None


class AgentLoop:
    def __init__(
        self,
        *,
        provider: ModelProvider,
        event_store: EventStore,
        tool_registry: ToolRegistry,
        completion_validator: CompletionValidator,
        clock: Callable[[], datetime],
        id_factory: Callable[[], UUID],
        action_parser: ActionParser | None = None,
        context_builder: ContextBuilder | None = None,
        stop_policy: StopPolicy | None = None,
        compaction_policy: ContextCompactionPolicy | None = None,
        compactor: ContextCompactor | None = None,
        summary_writer: SummaryWriter | None = None,
        token_estimator: TokenEstimator | None = None,
        checkpoint_writer: CheckpointWriter | None = None,
        next_checkpoint_version: int = 1,
        cancellation: CancellationSignal | None = None,
    ) -> None:
        self.provider = provider
        self.event_store = event_store
        self.tool_registry = tool_registry
        self.completion_validator = completion_validator
        self.clock = clock
        self.id_factory = id_factory
        self.action_parser = action_parser or ActionParser()
        self.context_builder = context_builder or ContextBuilder()
        self.stop_policy = stop_policy or StopPolicy()
        self.compaction_policy = compaction_policy or ContextCompactionPolicy()
        self.compactor = compactor or ContextCompactor(self.compaction_policy.config)
        self.summary_writer = summary_writer
        self.token_estimator = token_estimator or TokenEstimator()
        self.checkpoint_writer = checkpoint_writer
        self._next_checkpoint_version = next_checkpoint_version
        self.cancellation = cancellation

    async def run(
        self,
        run: AgentRun,
        *,
        _resume_state: LoopState | None = None,
        _approval_resume: bool = False,
    ) -> AgentRun:
        if _resume_state is None:
            if run.status is not RunStatus.CREATED:
                raise InvalidTransition("agent loop requires a created run")
            if run.workspace_ref.state is not WorkspaceState.READY:
                raise InvalidTransition("agent loop requires a ready workspace")

            started_at = self.clock()
            usage = run.budget_usage
            observations: tuple[Observation, ...] = ()
            records: tuple[ContextToolRecord, ...] = ()
            summary: ContextSummary | None = None
            summary_artifact_id: UUID | None = None
            completed_tool_call_ids: set[UUID] = set()
            last_test_status = TestStatus.UNKNOWN
            journal = EventJournal(
                run_id=run.id,
                event_store=self.event_store,
                clock=self.clock,
                id_factory=self.id_factory,
            )
            await journal.append(
                EventType.RUN_CREATED,
                RunCreatedPayload(spec=run.spec, budget=run.budget),
            )
            run = transition_run(
                run,
                RunStatus.RUNNING,
                at=self.clock(),
                expected_version=run.version,
            )
            await journal.append(EventType.RUN_STARTED, EmptyPayload())
            await self._write_checkpoint(
                run,
                usage,
                journal,
                observations,
                records,
                summary_artifact_id,
                completed_tool_call_ids,
                last_test_status,
            )
        else:
            if run.status is not RunStatus.RUNNING:
                raise InvalidTransition("resume requires a running run")
            if run.workspace_ref.state is not WorkspaceState.READY:
                raise InvalidTransition("resume requires a ready workspace")
            started_at = self.clock() - timedelta(seconds=run.budget_usage.elapsed_seconds)
            usage = run.budget_usage
            observations = _resume_state.observations
            records = _resume_state.records
            summary = _resume_state.context_summary
            summary_artifact_id = _resume_state.context_summary_artifact_id
            completed_tool_call_ids = set(_resume_state.completed_tool_call_ids)
            last_test_status = _resume_state.last_test_status
            journal = EventJournal(
                run_id=run.id,
                event_store=self.event_store,
                clock=self.clock,
                id_factory=self.id_factory,
                start_sequence=run.last_event_sequence,
            )

        if _approval_resume:
            continuation = await self._continue_approval(
                run,
                usage,
                journal,
                _resume_state,
                observations,
                records,
                summary_artifact_id,
                completed_tool_call_ids,
                last_test_status,
                started_at,
            )
            if continuation.terminal is not None:
                return continuation.terminal
            run = continuation.run
            usage = continuation.usage
            observations = continuation.observations
            records = continuation.records
            completed_tool_call_ids = continuation.completed_tool_call_ids
            last_test_status = continuation.last_test_status

        while True:
            now = self.clock()
            usage = _elapsed_usage(usage, now=now, started_at=started_at)
            run = _with_runtime_projection(
                run,
                usage=usage,
                last_event_sequence=journal.last_sequence,
            )
            if self._cancellation_requested():
                return await self._cancel(
                    run,
                    usage,
                    journal,
                    observations,
                    records,
                    summary_artifact_id,
                    completed_tool_call_ids,
                    last_test_status,
                )
            stop = self.stop_policy.check(
                run=run,
                usage=usage,
                now=now,
                started_at=started_at,
            )
            if stop is not None:
                return await self._fail(run, usage, journal, stop)

            remaining_output = run.budget.max_output_tokens - usage.output_tokens
            request = self.context_builder.build(
                run,
                summary,
                records,
                remaining_output_tokens=remaining_output,
            )
            remaining_input = max(run.budget.max_input_tokens - usage.input_tokens, 0)
            estimated_input = self.token_estimator.estimate_request(request)
            decision = self.compaction_policy.decide(
                run,
                records,
                estimated_input_tokens=estimated_input,
                remaining_input_tokens=remaining_input,
            )
            if decision.should_compact:
                await journal.append(
                    EventType.CONTEXT_COMPACTION_STARTED,
                    ContextCompactionStartedPayload(
                        step=usage.steps_completed,
                        reason=decision.reason or "context_limit",
                        estimated_input_tokens=estimated_input,
                    ),
                )
                if self.summary_writer is None:
                    return await self._fail(
                        run,
                        usage,
                        journal,
                        LoopStop(
                            ErrorCode.CONTEXT_COMPACTION_FAILED,
                            "context summary writer is unavailable",
                        ),
                    )
                try:
                    draft = self.compactor.compact(run, records, summary)
                    artifact_id = await self.summary_writer(run, draft.summary.text)
                except Exception:
                    return await self._fail(
                        run,
                        usage,
                        journal,
                        LoopStop(
                            ErrorCode.CONTEXT_COMPACTION_FAILED,
                            "context compaction failed",
                        ),
                    )
                summary = draft.summary
                summary_artifact_id = artifact_id
                records = records[-self.compaction_policy.config.keep_recent_records :]
                request = self.context_builder.build(
                    run,
                    summary,
                    records,
                    remaining_output_tokens=remaining_output,
                )
                estimated_input = self.token_estimator.estimate_request(request)
                await journal.append(
                    EventType.CONTEXT_COMPACTED,
                    ContextCompactedPayload(
                        step=usage.steps_completed,
                        summary_artifact_id=artifact_id,
                        input_tokens_after=estimated_input,
                    ),
                )
                await self._write_checkpoint(
                    run,
                    usage,
                    journal,
                    observations,
                    records,
                    summary_artifact_id,
                    completed_tool_call_ids,
                    last_test_status,
                )
                if self._cancellation_requested():
                    return await self._cancel(
                        run,
                        usage,
                        journal,
                        observations,
                        records,
                        summary_artifact_id,
                        completed_tool_call_ids,
                        last_test_status,
                    )
            if estimated_input > remaining_input:
                return await self._fail(
                    run,
                    usage,
                    journal,
                    LoopStop(ErrorCode.BUDGET_EXHAUSTED, "max_input_tokens reached"),
                )
            await journal.append(
                EventType.MODEL_REQUESTED,
                ModelRequestedPayload(
                    step=usage.steps_completed,
                    provider=self._provider_value("name", "provider"),
                    model=self._provider_value("model", "unknown"),
                ),
            )
            try:
                response = await self.provider.generate(request)
            except Exception:
                return await self._fail(
                    run,
                    usage,
                    journal,
                    LoopStop(ErrorCode.MODEL_ERROR, "model provider failed"),
                )

            await journal.append(
                EventType.MODEL_RESPONDED,
                ModelRespondedPayload(
                    step=usage.steps_completed,
                    input_tokens=response.input_tokens,
                    output_tokens=response.output_tokens,
                    cost_usd=response.cost_usd,
                ),
            )
            usage = add_budget_usage(
                usage,
                BudgetDelta(
                    steps=1,
                    input_tokens=response.input_tokens,
                    output_tokens=response.output_tokens,
                    cost_usd=response.cost_usd or Decimal("0"),
                ),
            )
            now = self.clock()
            usage = _elapsed_usage(usage, now=now, started_at=started_at)
            run = _with_runtime_projection(
                run,
                usage=usage,
                last_event_sequence=journal.last_sequence,
            )
            if self._cancellation_requested():
                return await self._cancel(
                    run,
                    usage,
                    journal,
                    observations,
                    records,
                    summary_artifact_id,
                    completed_tool_call_ids,
                    last_test_status,
                )
            stop = self.stop_policy.check(
                run=run,
                usage=usage,
                now=now,
                started_at=started_at,
            )
            if stop is not None:
                return await self._fail(run, usage, journal, stop)

            try:
                action = self.action_parser.parse(response)
            except ActionParseError:
                await journal.append(
                    EventType.ACTION_REJECTED,
                    ActionRejectedPayload(
                        step=usage.steps_completed,
                        error_code=ErrorCode.ACTION_INVALID,
                        message="model output is not a valid action",
                    ),
                )
                return await self._fail(
                    run,
                    usage,
                    journal,
                    LoopStop(ErrorCode.ACTION_INVALID, "invalid action"),
                )

            await journal.append(
                EventType.ACTION_PARSED,
                ActionParsedPayload(step=usage.steps_completed, action=action),
            )

            if isinstance(action, FinishAction):
                await self._write_checkpoint(
                    run,
                    usage,
                    journal,
                    observations,
                    records,
                    summary_artifact_id,
                    completed_tool_call_ids,
                    last_test_status,
                )
                try:
                    validation = await self.completion_validator(run, observations)
                except Exception:
                    return await self._fail(
                        run,
                        usage,
                        journal,
                        LoopStop(ErrorCode.INTERNAL_ERROR, "completion validation failed"),
                    )
                evidence_ok = validation.acceptance_kind is AcceptanceKind.NON_TEST or (
                    validation.acceptance_kind is AcceptanceKind.TESTED
                    and validation.test_status is TestStatus.PASSED
                )
                if not validation.passed or not evidence_ok:
                    return await self._fail(
                        run,
                        usage,
                        journal,
                        LoopStop(
                            ErrorCode.COMPLETION_UNVERIFIED,
                            "completion was not verified",
                        ),
                    )
                patch_artifact_id = validation.patch_artifact_id or _patch_artifact_id(records)
                completed = transition_run(
                    run,
                    RunStatus.COMPLETED,
                    at=self.clock(),
                    expected_version=run.version,
                    outcome=RunOutcome(
                        summary=validation.summary,
                        acceptance_kind=validation.acceptance_kind,
                        test_status=validation.test_status,
                        patch_artifact_id=patch_artifact_id,
                    ),
                )
                await journal.append(
                    EventType.RUN_COMPLETED,
                    RunCompletedPayload(
                        summary=validation.summary,
                        acceptance_kind=validation.acceptance_kind,
                        test_status=validation.test_status,
                        patch_artifact_id=patch_artifact_id,
                    ),
                )
                return _with_runtime_projection(
                    completed,
                    usage=usage,
                    last_event_sequence=journal.last_sequence,
                )

            prepared = self.tool_registry.prepare(action, run)
            tool_call_id = self.id_factory()
            policy_decision = (
                PolicyDecision.ASK
                if isinstance(action, RequestApprovalAction)
                and prepared.decision is not PolicyDecision.DENY
                else prepared.decision
            )
            await journal.append(
                EventType.POLICY_DECIDED,
                PolicyDecidedPayload(
                    tool_call_id=tool_call_id,
                    tool_name=action.tool_name,
                    decision=policy_decision,
                    reason_code=(
                        prepared.error_code.value
                        if prepared.error_code is not None
                        else policy_decision.value
                    ),
                ),
            )

            if policy_decision is PolicyDecision.ASK:
                approval_request_id = self.id_factory()
                approval = ApprovalRequest(
                    request_id=approval_request_id,
                    tool_call_id=tool_call_id,
                    tool_name=action.tool_name,
                    arguments_digest=prepared.arguments_digest,
                    arguments_preview=prepared.arguments_preview,
                    reason=action.reason,
                    requested_at=self.clock(),
                )
                waiting = transition_run(
                    run,
                    RunStatus.WAITING_APPROVAL,
                    at=self.clock(),
                    expected_version=run.version,
                    pending_approval=approval,
                )
                await journal.append(
                    EventType.APPROVAL_REQUESTED,
                    ApprovalRequestedPayload(
                        approval_request_id=approval_request_id,
                        tool_call_id=tool_call_id,
                        tool_name=action.tool_name,
                        arguments_digest=prepared.arguments_digest,
                        arguments_preview=prepared.arguments_preview,
                        reason=action.reason,
                    ),
                )
                return _with_runtime_projection(
                    waiting,
                    usage=usage,
                    last_event_sequence=journal.last_sequence,
                )

            if policy_decision is PolicyDecision.DENY:
                error_code = prepared.error_code or ErrorCode.TOOL_DENIED
                observation = Observation(
                    status=ToolCallStatus.DENIED,
                    summary=prepared.reason,
                    error_code=error_code,
                )
                await journal.append(
                    EventType.OBSERVATION_RECORDED,
                    ObservationRecordedPayload(
                        tool_call_id=tool_call_id,
                        observation=observation,
                    ),
                )
                observations = (*observations, observation)
                completed_tool_call_ids.add(tool_call_id)
                records = (
                    *records,
                    ContextToolRecord(
                        tool_call_id=tool_call_id,
                        tool_name=action.tool_name,
                        arguments_digest=prepared.arguments_digest,
                        observation=observation,
                    ),
                )
                await self._write_checkpoint(
                    run,
                    usage,
                    journal,
                    observations,
                    records,
                    summary_artifact_id,
                    completed_tool_call_ids,
                    last_test_status,
                )
                run = record_no_progress(
                    run,
                    at=self.clock(),
                    expected_version=run.version,
                )
                stop = self.stop_policy.check(
                    run=run,
                    usage=usage,
                    now=self.clock(),
                    started_at=started_at,
                )
                if stop is not None:
                    return await self._fail(run, usage, journal, stop)
                continue

            stop = self.stop_policy.check(
                run=run,
                usage=usage,
                now=self.clock(),
                started_at=started_at,
                checking_tool=True,
            )
            if stop is not None:
                return await self._fail(run, usage, journal, stop)

            run = _with_runtime_projection(
                run,
                usage=usage,
                last_event_sequence=journal.last_sequence,
            )
            if self._cancellation_requested():
                return await self._cancel(
                    run,
                    usage,
                    journal,
                    observations,
                    records,
                    summary_artifact_id,
                    completed_tool_call_ids,
                    last_test_status,
                )
            await journal.append(
                EventType.TOOL_STARTED,
                ToolStartedPayload(
                    tool_call_id=tool_call_id,
                    tool_name=action.tool_name,
                    arguments_digest=prepared.arguments_digest,
                ),
            )
            try:
                result = await self.tool_registry.execute(prepared, run)
            except ToolExecutionFailure as failure:
                error_code = failure.code
                observation = Observation(
                    status=ToolCallStatus.FAILED,
                    summary="tool execution failed",
                    error_code=error_code,
                )
                await journal.append(
                    EventType.TOOL_FAILED,
                    ToolFailedPayload(
                        tool_call_id=tool_call_id,
                        tool_name=action.tool_name,
                        error_code=error_code,
                        duration_ms=0,
                    ),
                )
                await journal.append(
                    EventType.OBSERVATION_RECORDED,
                    ObservationRecordedPayload(
                        tool_call_id=tool_call_id,
                        observation=observation,
                    ),
                )
                return await self._fail(
                    run,
                    usage,
                    journal,
                    LoopStop(error_code, "tool execution failed"),
                )

            usage = add_budget_usage(usage, BudgetDelta(tool_calls=1))
            run = _with_runtime_projection(
                run,
                usage=usage,
                last_event_sequence=journal.last_sequence,
            )
            observation = result.observation
            if observation.status is ToolCallStatus.SUCCEEDED:
                await journal.append(
                    EventType.TOOL_FINISHED,
                    ToolFinishedPayload(
                        tool_call_id=tool_call_id,
                        tool_name=action.tool_name,
                        observation=observation,
                        duration_ms=observation.duration_ms,
                    ),
                )
            else:
                await journal.append(
                    EventType.TOOL_FAILED,
                    ToolFailedPayload(
                        tool_call_id=tool_call_id,
                        tool_name=action.tool_name,
                        error_code=observation.error_code or ErrorCode.TOOL_EXECUTION_FAILED,
                        duration_ms=observation.duration_ms,
                    ),
                )
            await journal.append(
                EventType.OBSERVATION_RECORDED,
                ObservationRecordedPayload(
                    tool_call_id=tool_call_id,
                    observation=observation,
                ),
            )
            observations = (*observations, observation)
            completed_tool_call_ids.add(tool_call_id)
            if action.tool_name == "run_tests":
                raw_exit_code = observation.structured_data.get("exit_code")
                last_test_status = (
                    TestStatus.PASSED
                    if raw_exit_code == 0
                    else TestStatus.FAILED
                    if isinstance(raw_exit_code, int)
                    else TestStatus.UNKNOWN
                )
            records = (
                *records,
                ContextToolRecord(
                    tool_call_id=tool_call_id,
                    tool_name=action.tool_name,
                    arguments_digest=prepared.arguments_digest,
                    observation=observation,
                ),
            )
            await self._write_checkpoint(
                run,
                usage,
                journal,
                observations,
                records,
                summary_artifact_id,
                completed_tool_call_ids,
                last_test_status,
            )
            if result.made_progress:
                run = record_progress(
                    run,
                    at=self.clock(),
                    expected_version=run.version,
                )
            else:
                run = record_no_progress(
                    run,
                    at=self.clock(),
                    expected_version=run.version,
                )
            stop = self.stop_policy.check(
                run=run,
                usage=usage,
                now=self.clock(),
                started_at=started_at,
                checking_tool=True,
            )
            if stop is not None:
                return await self._fail(run, usage, journal, stop)

    async def _continue_approval(
        self,
        run: AgentRun,
        usage: BudgetUsage,
        journal: EventJournal,
        state: LoopState | None,
        observations: tuple[Observation, ...],
        records: tuple[ContextToolRecord, ...],
        summary_artifact_id: UUID | None,
        completed_tool_call_ids: set[UUID],
        last_test_status: TestStatus,
        started_at: datetime,
    ) -> _ApprovalContinuationResult:
        if state is None or state.pending_approval is None:
            raise InvalidTransition("approval continuation is missing")
        pending = state.pending_approval
        tool_call_id = pending.tool_call_id
        digest = arguments_digest(pending.action.arguments)
        run = _with_runtime_projection(
            run,
            usage=usage,
            last_event_sequence=journal.last_sequence,
        )

        if pending.decision is ApprovalDecision.DENY:
            observation = Observation(
                status=ToolCallStatus.DENIED,
                summary=(
                    "operator denied tool execution"
                    + (f": {pending.decision_reason[:500]}" if pending.decision_reason else "")
                ),
                error_code=ErrorCode.TOOL_DENIED,
            )
            await journal.append(
                EventType.OBSERVATION_RECORDED,
                ObservationRecordedPayload(
                    tool_call_id=tool_call_id,
                    observation=observation,
                ),
            )
            observations = (*observations, observation)
            completed_tool_call_ids.add(tool_call_id)
            records = (
                *records,
                ContextToolRecord(
                    tool_call_id=tool_call_id,
                    tool_name=pending.action.tool_name,
                    arguments_digest=digest,
                    observation=observation,
                ),
            )
            await self._write_checkpoint(
                run,
                usage,
                journal,
                observations,
                records,
                summary_artifact_id,
                completed_tool_call_ids,
                last_test_status,
            )
            run = record_no_progress(
                run,
                at=self.clock(),
                expected_version=run.version,
            )
            stop = self.stop_policy.check(
                run=run,
                usage=usage,
                now=self.clock(),
                started_at=started_at,
            )
            return _ApprovalContinuationResult(
                run=run,
                usage=usage,
                observations=observations,
                records=records,
                completed_tool_call_ids=completed_tool_call_ids,
                last_test_status=last_test_status,
                terminal=(
                    await self._fail(run, usage, journal, stop) if stop is not None else None
                ),
            )

        if pending.decision is not ApprovalDecision.APPROVE:
            raise InvalidTransition("approval decision is invalid")
        prepared = self.tool_registry.prepare(pending.action, run)
        if prepared.definition is None or prepared.arguments is None:
            stop = LoopStop(
                prepared.error_code or ErrorCode.TOOL_DENIED,
                "approved tool is no longer valid",
            )
            return _ApprovalContinuationResult(
                run=run,
                usage=usage,
                observations=observations,
                records=records,
                completed_tool_call_ids=completed_tool_call_ids,
                last_test_status=last_test_status,
                terminal=await self._fail(run, usage, journal, stop),
            )

        stop = self.stop_policy.check(
            run=run,
            usage=usage,
            now=self.clock(),
            started_at=started_at,
            checking_tool=True,
        )
        if stop is not None:
            return _ApprovalContinuationResult(
                run=run,
                usage=usage,
                observations=observations,
                records=records,
                completed_tool_call_ids=completed_tool_call_ids,
                last_test_status=last_test_status,
                terminal=await self._fail(run, usage, journal, stop),
            )

        await journal.append(
            EventType.TOOL_STARTED,
            ToolStartedPayload(
                tool_call_id=tool_call_id,
                tool_name=pending.action.tool_name,
                arguments_digest=digest,
            ),
        )
        try:
            result = await self.tool_registry.execute_approved(prepared, run)
        except ToolExecutionFailure as failure:
            observation = Observation(
                status=ToolCallStatus.FAILED,
                summary="approved tool execution failed",
                error_code=failure.code,
            )
            await journal.append(
                EventType.TOOL_FAILED,
                ToolFailedPayload(
                    tool_call_id=tool_call_id,
                    tool_name=pending.action.tool_name,
                    error_code=failure.code,
                    duration_ms=0,
                ),
            )
            await journal.append(
                EventType.OBSERVATION_RECORDED,
                ObservationRecordedPayload(
                    tool_call_id=tool_call_id,
                    observation=observation,
                ),
            )
            stop = LoopStop(failure.code, "approved tool execution failed")
            return _ApprovalContinuationResult(
                run=run,
                usage=usage,
                observations=observations,
                records=records,
                completed_tool_call_ids=completed_tool_call_ids,
                last_test_status=last_test_status,
                terminal=await self._fail(run, usage, journal, stop),
            )

        usage = add_budget_usage(usage, BudgetDelta(tool_calls=1))
        run = _with_runtime_projection(
            run,
            usage=usage,
            last_event_sequence=journal.last_sequence,
        )
        observation = result.observation
        await journal.append(
            EventType.TOOL_FINISHED,
            ToolFinishedPayload(
                tool_call_id=tool_call_id,
                tool_name=pending.action.tool_name,
                observation=observation,
                duration_ms=observation.duration_ms,
            ),
        )
        await journal.append(
            EventType.OBSERVATION_RECORDED,
            ObservationRecordedPayload(
                tool_call_id=tool_call_id,
                observation=observation,
            ),
        )
        observations = (*observations, observation)
        completed_tool_call_ids.add(tool_call_id)
        if pending.action.tool_name == "run_tests":
            raw_exit_code = observation.structured_data.get("exit_code")
            last_test_status = (
                TestStatus.PASSED
                if raw_exit_code == 0
                else TestStatus.FAILED
                if isinstance(raw_exit_code, int)
                else TestStatus.UNKNOWN
            )
        records = (
            *records,
            ContextToolRecord(
                tool_call_id=tool_call_id,
                tool_name=pending.action.tool_name,
                arguments_digest=digest,
                observation=observation,
            ),
        )
        await self._write_checkpoint(
            run,
            usage,
            journal,
            observations,
            records,
            summary_artifact_id,
            completed_tool_call_ids,
            last_test_status,
        )
        run = (
            record_progress(run, at=self.clock(), expected_version=run.version)
            if result.made_progress
            else record_no_progress(run, at=self.clock(), expected_version=run.version)
        )
        stop = self.stop_policy.check(
            run=run,
            usage=usage,
            now=self.clock(),
            started_at=started_at,
            checking_tool=True,
        )
        return _ApprovalContinuationResult(
            run=run,
            usage=usage,
            observations=observations,
            records=records,
            completed_tool_call_ids=completed_tool_call_ids,
            last_test_status=last_test_status,
            terminal=(await self._fail(run, usage, journal, stop) if stop is not None else None),
        )

    async def resume(
        self,
        run: AgentRun,
        state: LoopState,
        *,
        next_checkpoint_version: int | None = None,
    ) -> AgentRun:
        if next_checkpoint_version is not None:
            self._next_checkpoint_version = next_checkpoint_version
        return await self.run(run, _resume_state=state)

    async def resume_after_approval(
        self,
        run: AgentRun,
        state: LoopState,
        *,
        next_checkpoint_version: int | None = None,
    ) -> AgentRun:
        if state.pending_approval is None or state.pending_approval.decision is None:
            raise InvalidTransition("approval continuation is incomplete")
        if next_checkpoint_version is not None:
            self._next_checkpoint_version = next_checkpoint_version
        return await self.run(run, _resume_state=state, _approval_resume=True)

    def _cancellation_requested(self) -> bool:
        return self.cancellation is not None and self.cancellation.requested

    async def _cancel(
        self,
        run: AgentRun,
        usage: BudgetUsage,
        journal: EventJournal,
        observations: tuple[Observation, ...],
        records: tuple[ContextToolRecord, ...],
        summary_artifact_id: UUID | None,
        completed_tool_call_ids: set[UUID],
        last_test_status: TestStatus,
    ) -> AgentRun:
        await self._write_checkpoint(
            run,
            usage,
            journal,
            observations,
            records,
            summary_artifact_id,
            completed_tool_call_ids,
            last_test_status,
        )
        reason = (
            self.cancellation.reason
            if self.cancellation is not None and self.cancellation.reason is not None
            else "user_requested"
        )
        cancelled = transition_run(
            run,
            RunStatus.CANCELLED,
            at=self.clock(),
            expected_version=run.version,
        )
        await journal.append(
            EventType.RUN_CANCELLED,
            RunCancelledPayload(reason=reason, cancelled_by="operator"),
        )
        return _with_runtime_projection(
            cancelled,
            usage=usage,
            last_event_sequence=journal.last_sequence,
        )

    async def _write_checkpoint(
        self,
        run: AgentRun,
        usage: BudgetUsage,
        journal: EventJournal,
        observations: tuple[Observation, ...],
        records: tuple[ContextToolRecord, ...],
        summary_artifact_id: UUID | None,
        completed_tool_call_ids: set[UUID],
        last_test_status: TestStatus,
    ) -> None:
        _ = observations, records
        if self.checkpoint_writer is None:
            return
        checkpoint = Checkpoint(
            checkpoint_id=self.id_factory(),
            run_id=run.id,
            version=self._next_checkpoint_version,
            last_event_sequence=journal.last_sequence,
            next_step=usage.steps_completed + 1,
            completed_tool_call_ids=tuple(sorted(completed_tool_call_ids, key=str)),
            workspace_ref=run.workspace_ref,
            context_summary_artifact_id=summary_artifact_id,
            last_test_status=last_test_status,
            created_at=self.clock(),
        )
        await self.checkpoint_writer(run, checkpoint)
        self._next_checkpoint_version += 1
        await journal.append(
            EventType.CHECKPOINT_SAVED,
            CheckpointSavedPayload(
                checkpoint_id=checkpoint.checkpoint_id,
                last_event_sequence=checkpoint.last_event_sequence,
            ),
        )

    def _provider_value(self, attribute: str, default: str) -> str:
        value = getattr(self.provider, attribute, default)
        return value if isinstance(value, str) else default

    async def _fail(
        self,
        run: AgentRun,
        usage: BudgetUsage,
        journal: EventJournal,
        stop: LoopStop,
    ) -> AgentRun:
        failed = transition_run(
            run,
            RunStatus.FAILED,
            at=self.clock(),
            expected_version=run.version,
            failure_code=stop.error_code,
            outcome=RunOutcome(
                summary=stop.reason,
                error_code=stop.error_code,
            ),
        )
        await journal.append(
            EventType.RUN_FAILED,
            RunFailedPayload(
                error_code=stop.error_code,
                summary=stop.reason,
            ),
        )
        return _with_runtime_projection(
            failed,
            usage=usage,
            last_event_sequence=journal.last_sequence,
        )


def _patch_artifact_id(records: tuple[ContextToolRecord, ...]) -> UUID | None:
    for record in reversed(records):
        if record.tool_name != "apply_patch":
            continue
        value = record.observation.structured_data.get("artifact_id")
        if isinstance(value, str):
            try:
                return UUID(value)
            except ValueError:
                return None
    return None
