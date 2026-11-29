import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any, cast
from uuid import UUID

from repairpilot.application.errors import (
    ApprovalNotPending,
    ArtifactNotFound,
    IdempotencyInProgress,
    IdempotencyKeyConflict,
    IdempotencyKeyInvalid,
    RunNotFound,
)
from repairpilot.application.execution import (
    ActiveExecution,
    ActiveRunControl,
    ApprovalResumableLoop,
    RecoveryFactory,
    RunExecution,
    RunExecutionFactory,
    RunTaskManager,
)
from repairpilot.application.idempotency import canonical_request_hash
from repairpilot.domain.artifacts import ArtifactRef
from repairpilot.domain.budgets import RunBudget
from repairpilot.domain.checkpoint import validate_checkpoint_for_resume
from repairpilot.domain.enums import (
    ApprovalDecision,
    ArtifactKind,
    EventType,
    RunStatus,
    WorkspaceState,
)
from repairpilot.domain.errors import (
    ErrorCode,
    RunLeaseConflict,
    RunNotResumable,
    RunVersionConflict,
)
from repairpilot.domain.events import (
    AgentEvent,
    ApprovalDeniedPayload,
    ApprovalGrantedPayload,
    RunCancelledPayload,
    RunFailedPayload,
    RunResumedPayload,
)
from repairpilot.domain.lease import RunLease
from repairpilot.domain.run import (
    TERMINAL_STATUSES,
    AgentRun,
    RunSpec,
    new_run,
    record_workspace_cleanup,
    transition_run,
)
from repairpilot.domain.workspace import WorkspaceRef, transition_workspace
from repairpilot.ports.artifact_store import ArtifactStore
from repairpilot.ports.event_store import EventStore
from repairpilot.ports.idempotency_store import (
    IdempotencyClaim,
    IdempotencyDecision,
    IdempotencyStore,
)
from repairpilot.ports.lease_store import LeaseStore
from repairpilot.ports.run_store import RunCursor, RunPage, RunStore
from repairpilot.runtime.cancellation import CancellationSignal
from repairpilot.runtime.context_models import ContextSummary
from repairpilot.runtime.event_journal import EventJournal
from repairpilot.runtime.replay import EventReplay
from repairpilot.runtime.token_estimator import TokenEstimator


class RepositoryKind(StrEnum):
    FIXTURE = "FIXTURE"
    LOCAL_PATH = "LOCAL_PATH"


@dataclass(frozen=True, slots=True)
class RepositorySelection:
    kind: RepositoryKind
    fixture_id: str | None = None
    path: str | None = None


@dataclass(frozen=True, slots=True)
class CreateRunCommand:
    repository: RepositorySelection
    task: str
    base_commit: str | None
    test_command: tuple[str, ...]
    allowed_paths: tuple[str, ...]
    budget: RunBudget
    provider_profile: str


@dataclass(frozen=True, slots=True)
class RunOperationResult:
    run: AgentRun
    replayed: bool


class RunService:
    def __init__(
        self,
        *,
        run_store: RunStore,
        event_store: EventStore,
        lease_store: LeaseStore,
        artifact_store: ArtifactStore,
        idempotency_store: IdempotencyStore,
        execution_factory: RunExecutionFactory,
        recovery_factory: RecoveryFactory | None = None,
        active_control: ActiveRunControl | None = None,
        task_manager: RunTaskManager | None = None,
        clock: Callable[[], datetime],
        id_factory: Callable[[], UUID],
        lease_ttl_seconds: int = 60,
        heartbeat_interval_seconds: float | None = None,
    ) -> None:
        self._run_store = run_store
        self._event_store = event_store
        self._lease_store = lease_store
        self._artifact_store = artifact_store
        self._idempotency_store = idempotency_store
        self._execution_factory = execution_factory
        self._recovery_factory = recovery_factory
        self._active_control = active_control or ActiveRunControl()
        self._task_manager = task_manager or RunTaskManager(
            active_control=self._active_control,
        )
        self._clock = clock
        self._id_factory = id_factory
        self._lease_ttl_seconds = lease_ttl_seconds
        self._heartbeat_interval_seconds = heartbeat_interval_seconds

    async def shutdown(self) -> None:
        await self._task_manager.shutdown()

    async def create(
        self,
        command: CreateRunCommand,
        *,
        idempotency_key: str,
    ) -> RunOperationResult:
        validate_idempotency_key(idempotency_key)
        request_hash = canonical_request_hash(_command_payload(command))
        claim = await self._idempotency_store.claim(
            "CREATE_RUN",
            idempotency_key,
            request_hash,
            now=self._clock(),
        )
        replayed = self._replay_result(claim)
        if replayed is not None:
            return replayed

        cancellation = CancellationSignal()
        execution: RunExecution | None = None
        lease = None
        run: AgentRun | None = None
        active = None
        heartbeat_task: asyncio.Task[None] | None = None
        workspace_cleaned = False
        try:
            execution = await self._execution_factory.start(
                command,
                cancellation=cancellation,
            )
            run = new_run(
                run_id=self._id_factory(),
                spec=RunSpec(
                    task=command.task,
                    repo_ref=repository_ref_for(command.repository),
                    base_commit=command.base_commit,
                    test_command=command.test_command,
                    allowed_paths=command.allowed_paths,
                    provider_profile=command.provider_profile,
                ),
                budget=command.budget,
                workspace_ref=execution.workspace_ref,
                created_at=self._clock(),
            )
            await self._run_store.save(run, expected_version=None)
            lease = await self._lease_store.acquire(
                run.id,
                self._id_factory(),
                now=self._clock(),
                ttl_seconds=self._lease_ttl_seconds,
            )
            if lease is None:
                raise RunLeaseConflict("run lease is already held")

            active = self._active_control.register(run.id, cancellation)
            heartbeat_task = asyncio.create_task(self._renew_lease(lease, cancellation))
            result = await execution.loop.run(run)
            result = await self._save_latest(result)
            if result.status in TERMINAL_STATUSES:
                result = await self._cleanup_workspace(execution, result)
            workspace_cleaned = True
            await self._idempotency_store.complete(
                "CREATE_RUN",
                idempotency_key,
                run_id=result.id,
                result_json=result.model_dump(mode="json", exclude_computed_fields=True),
                error_code=result.failure_code.value if result.failure_code is not None else None,
                now=self._clock(),
            )
            active.complete(result)
            return RunOperationResult(run=result, replayed=False)
        except Exception as exc:
            if active is not None:
                active.fail(exc)
            if run is None:
                await self._idempotency_store.abandon("CREATE_RUN", idempotency_key)
            elif isinstance(exc, RunLeaseConflict):
                await self._idempotency_store.complete(
                    "CREATE_RUN",
                    idempotency_key,
                    run_id=run.id,
                    result_json=None,
                    error_code=exc.code.value,
                    now=self._clock(),
                )
            raise
        finally:
            if execution is not None and not workspace_cleaned:
                await execution.workspace_runtime.destroy(execution.workspace_ref)
            if lease is not None:
                await self._lease_store.release(lease)
            if heartbeat_task is not None:
                heartbeat_task.cancel()
                await asyncio.gather(heartbeat_task, return_exceptions=True)
            if active is not None and run is not None:
                self._active_control.unregister(run.id)

    async def start(
        self,
        command: CreateRunCommand,
        *,
        idempotency_key: str,
    ) -> RunOperationResult:
        validate_idempotency_key(idempotency_key)
        scope = "START_RUN"
        request_hash = canonical_request_hash(_command_payload(command))
        claim = await self._idempotency_store.claim(
            scope,
            idempotency_key,
            request_hash,
            now=self._clock(),
        )
        replayed = await self._replay_start_result(claim)
        if replayed is not None:
            return replayed

        cancellation = CancellationSignal()
        execution: RunExecution | None = None
        lease: RunLease | None = None
        run: AgentRun | None = None
        active: ActiveExecution | None = None
        heartbeat_task: asyncio.Task[None] | None = None
        scheduled = False
        workspace_cleaned = False
        try:
            execution = await self._execution_factory.start(
                command,
                cancellation=cancellation,
            )
            run = new_run(
                run_id=self._id_factory(),
                spec=RunSpec(
                    task=command.task,
                    repo_ref=repository_ref_for(command.repository),
                    base_commit=command.base_commit,
                    test_command=command.test_command,
                    allowed_paths=command.allowed_paths,
                    provider_profile=command.provider_profile,
                ),
                budget=command.budget,
                workspace_ref=execution.workspace_ref,
                created_at=self._clock(),
            )
            await self._run_store.save(run, expected_version=None)
            lease = await self._lease_store.acquire(
                run.id,
                self._id_factory(),
                now=self._clock(),
                ttl_seconds=self._lease_ttl_seconds,
            )
            if lease is None:
                raise RunLeaseConflict("run lease is already held")

            active = self._active_control.register(run.id, cancellation)
            heartbeat_task = asyncio.create_task(self._renew_lease(lease, cancellation))
            await self._complete_run_operation(scope, idempotency_key, run)
            self._task_manager.spawn(
                run.id,
                self._execute_started(
                    run,
                    execution,
                    lease,
                    active,
                    heartbeat_task,
                ),
            )
            scheduled = True
            return RunOperationResult(run=run, replayed=False)
        except asyncio.CancelledError as exc:
            if active is not None:
                active.fail(exc)
            await self._idempotency_store.abandon(scope, idempotency_key)
            if run is not None and execution is not None:
                try:
                    failed = await self._fail_unexpected(run.id)
                    if failed.status in TERMINAL_STATUSES:
                        await self._cleanup_workspace(execution, failed)
                        workspace_cleaned = True
                except Exception:
                    pass
            raise
        except Exception as exc:
            if active is not None:
                active.fail(exc)
            if run is not None and execution is not None:
                try:
                    failed = await self._fail_unexpected(run.id)
                    if failed.status in TERMINAL_STATUSES:
                        await self._cleanup_workspace(execution, failed)
                        workspace_cleaned = True
                except Exception:
                    pass
            if run is None:
                await self._idempotency_store.abandon(scope, idempotency_key)
            raise
        finally:
            if not scheduled:
                if execution is not None and not workspace_cleaned:
                    await execution.workspace_runtime.destroy(execution.workspace_ref)
                if lease is not None:
                    await self._lease_store.release(lease)
                if heartbeat_task is not None:
                    heartbeat_task.cancel()
                    await asyncio.gather(heartbeat_task, return_exceptions=True)
                if active is not None and run is not None:
                    self._active_control.unregister(run.id)

    async def _execute_started(
        self,
        run: AgentRun,
        execution: RunExecution,
        lease: RunLease,
        active: ActiveExecution,
        heartbeat_task: asyncio.Task[None],
    ) -> None:
        try:
            result = await execution.loop.run(run)
            result = await self._save_latest(result)
            if result.status in TERMINAL_STATUSES:
                result = await self._cleanup_workspace(execution, result)
            active.complete(result)
        except asyncio.CancelledError as exc:
            active.fail(exc)
            raise
        except Exception as exc:
            try:
                result = await self._fail_unexpected(run.id)
                if result.status in TERMINAL_STATUSES:
                    result = await self._cleanup_workspace(execution, result)
                active.complete(result)
            except Exception:
                active.fail(exc)
        finally:
            await self._lease_store.release(lease)
            heartbeat_task.cancel()
            await asyncio.gather(heartbeat_task, return_exceptions=True)
            self._active_control.unregister(run.id)

    async def decide_approval(
        self,
        run_id: UUID,
        *,
        approval_request_id: UUID,
        decision: ApprovalDecision,
        expected_version: int,
        reason: str,
        idempotency_key: str,
    ) -> RunOperationResult:
        validate_idempotency_key(idempotency_key)
        scope = f"DECIDE_APPROVAL:{run_id}"
        request_hash = canonical_request_hash(
            {
                "run_id": str(run_id),
                "approval_request_id": str(approval_request_id),
                "decision": decision.value,
                "expected_version": expected_version,
                "reason": reason,
            }
        )
        claim = await self._idempotency_store.claim(
            scope,
            idempotency_key,
            request_hash,
            now=self._clock(),
        )
        replayed = await self._replay_start_result(claim)
        if replayed is not None:
            return replayed

        run = await self._require_run(run_id)
        pending = run.pending_approval
        if run.version != expected_version:
            await self._complete_error(
                scope,
                idempotency_key,
                RunVersionConflict.code.value,
                run_id=run.id,
            )
            raise RunVersionConflict("run version conflict")
        if (
            run.status is not RunStatus.WAITING_APPROVAL
            or pending is None
            or pending.request_id != approval_request_id
        ):
            await self._complete_error(
                scope,
                idempotency_key,
                ApprovalNotPending.code,
                run_id=run.id,
            )
            raise ApprovalNotPending("approval request is not pending")

        cancellation = CancellationSignal()
        execution: RunExecution | None = None
        lease: RunLease | None = None
        active: ActiveExecution | None = None
        heartbeat_task: asyncio.Task[None] | None = None
        scheduled = False
        transitioned = False
        try:
            lease = await self._lease_store.acquire(
                run.id,
                self._id_factory(),
                now=self._clock(),
                ttl_seconds=self._lease_ttl_seconds,
            )
            if lease is None:
                raise RunLeaseConflict("run lease is already held")
            execution = await self._execution_factory.restore(
                run,
                cancellation=cancellation,
            )
            active = self._active_control.register(run.id, cancellation)
            heartbeat_task = asyncio.create_task(self._renew_lease(lease, cancellation))
            latest_sequence = await self._latest_sequence(run.id)
            journal = EventJournal(
                run_id=run.id,
                event_store=self._event_store,
                clock=self._clock,
                id_factory=self._id_factory,
                start_sequence=latest_sequence,
            )
            if decision is ApprovalDecision.APPROVE:
                await journal.append(
                    EventType.APPROVAL_GRANTED,
                    ApprovalGrantedPayload(
                        tool_call_id=pending.tool_call_id,
                        decision_reason=reason,
                    ),
                )
            else:
                await journal.append(
                    EventType.APPROVAL_DENIED,
                    ApprovalDeniedPayload(
                        tool_call_id=pending.tool_call_id,
                        decision_reason=reason,
                    ),
                )
            running = transition_run(
                run,
                RunStatus.RUNNING,
                at=self._clock(),
                expected_version=run.version,
            ).model_copy(update={"last_event_sequence": journal.last_sequence})
            await self._run_store.save(running, expected_version=run.version)
            transitioned = True
            await self._complete_run_operation(scope, idempotency_key, running)
            self._task_manager.spawn(
                running.id,
                self._execute_approval(
                    running,
                    execution,
                    lease,
                    active,
                    heartbeat_task,
                    approval_request_id=approval_request_id,
                    decision=decision,
                ),
            )
            scheduled = True
            return RunOperationResult(run=running, replayed=False)
        except asyncio.CancelledError as exc:
            if active is not None:
                active.fail(exc)
            await self._idempotency_store.abandon(scope, idempotency_key)
            if transitioned and execution is not None:
                try:
                    failed = await self._fail_unexpected(run.id)
                    if failed.status in TERMINAL_STATUSES:
                        await self._cleanup_workspace(execution, failed)
                except Exception:
                    pass
            raise
        except Exception as exc:
            if active is not None:
                active.fail(exc)
            await self._idempotency_store.abandon(scope, idempotency_key)
            if transitioned and execution is not None:
                try:
                    failed = await self._fail_unexpected(run.id)
                    if failed.status in TERMINAL_STATUSES:
                        await self._cleanup_workspace(execution, failed)
                except Exception:
                    pass
            raise
        finally:
            if not scheduled:
                if lease is not None:
                    await self._lease_store.release(lease)
                if heartbeat_task is not None:
                    heartbeat_task.cancel()
                    await asyncio.gather(heartbeat_task, return_exceptions=True)
                if active is not None:
                    self._active_control.unregister(run.id)

    async def _execute_approval(
        self,
        run: AgentRun,
        execution: RunExecution,
        lease: RunLease,
        active: ActiveExecution,
        heartbeat_task: asyncio.Task[None],
        *,
        approval_request_id: UUID,
        decision: ApprovalDecision,
    ) -> None:
        try:
            attached = await execution.workspace_runtime.attach(run.workspace_ref)
            checkpoint = await self._event_store.latest_checkpoint(run.id)
            if checkpoint is None:
                raise RunNotResumable("run has no checkpoint")
            events = await self._load_events(run.id)
            latest_sequence = events[-1].sequence if events else 0
            reconciled = run.model_copy(update={"last_event_sequence": latest_sequence})
            validate_checkpoint_for_resume(
                checkpoint,
                reconciled,
                persisted_event_sequence=latest_sequence,
            )
            events_after = tuple(
                event for event in events if event.sequence > checkpoint.last_event_sequence
            )
            summary = await self._load_context_summary(
                run.id,
                checkpoint.context_summary_artifact_id,
                source_observation_count=len(events_after),
            )
            state = EventReplay().reconstruct(checkpoint, events_after, summary)
            pending = state.pending_approval
            if (
                pending is None
                or pending.request_id != approval_request_id
                or pending.decision is not decision
            ):
                raise ApprovalNotPending("approval state does not match decision")
            journal = EventJournal(
                run_id=run.id,
                event_store=self._event_store,
                clock=self._clock,
                id_factory=self._id_factory,
                start_sequence=latest_sequence,
            )
            await journal.append(
                EventType.RUN_RESUMED,
                RunResumedPayload(
                    checkpoint_id=checkpoint.checkpoint_id,
                    previous_sequence=latest_sequence,
                ),
            )
            resumed = reconciled.model_copy(
                update={
                    "workspace_ref": attached,
                    "last_event_sequence": journal.last_sequence,
                }
            )
            approval_loop = cast(ApprovalResumableLoop, execution.loop)
            result = await approval_loop.resume_after_approval(
                resumed,
                state,
                next_checkpoint_version=checkpoint.version + 1,
            )
            result = await self._save_latest(result)
            if result.status in TERMINAL_STATUSES:
                result = await self._cleanup_workspace(execution, result)
            active.complete(result)
        except asyncio.CancelledError as exc:
            active.fail(exc)
            raise
        except Exception as exc:
            try:
                result = await self._fail_unexpected(run.id)
                if result.status in TERMINAL_STATUSES:
                    result = await self._cleanup_workspace(execution, result)
                active.complete(result)
            except Exception:
                active.fail(exc)
        finally:
            await self._lease_store.release(lease)
            heartbeat_task.cancel()
            await asyncio.gather(heartbeat_task, return_exceptions=True)
            self._active_control.unregister(run.id)

    async def get(self, run_id: UUID) -> AgentRun:
        return await self._require_run(run_id)

    async def list_runs(
        self,
        *,
        status: RunStatus | None,
        limit: int,
        cursor: RunCursor | None,
    ) -> RunPage:
        return await self._run_store.list_runs(
            status=status,
            limit=limit,
            cursor=cursor,
        )

    async def list_events(
        self,
        run_id: UUID,
        *,
        after_sequence: int,
        limit: int,
    ) -> tuple[AgentEvent, ...]:
        await self._require_run(run_id)
        return await self._event_store.list_events(
            run_id,
            after_sequence=after_sequence,
            limit=limit,
        )

    async def list_artifacts(self, run_id: UUID) -> tuple[ArtifactRef, ...]:
        await self._require_run(run_id)
        return await self._artifact_store.list(run_id)

    async def read_artifact(
        self,
        run_id: UUID,
        artifact_id: UUID,
    ) -> tuple[ArtifactRef, bytes]:
        await self._require_run(run_id)
        reference = next(
            (
                item
                for item in await self._artifact_store.list(run_id)
                if item.artifact_id == artifact_id
            ),
            None,
        )
        if reference is None:
            raise ArtifactNotFound("artifact was not found")
        return reference, await self._artifact_store.get(reference)

    async def cancel(
        self,
        run_id: UUID,
        *,
        expected_version: int,
        reason: str,
        idempotency_key: str,
    ) -> RunOperationResult:
        validate_idempotency_key(idempotency_key)
        scope = f"CANCEL_RUN:{run_id}"
        request_hash = canonical_request_hash(
            {
                "run_id": str(run_id),
                "expected_version": expected_version,
                "reason": reason,
            }
        )
        claim = await self._idempotency_store.claim(
            scope,
            idempotency_key,
            request_hash,
            now=self._clock(),
        )
        replayed = self._replay_result(claim)
        if replayed is not None:
            return replayed

        run = await self._require_run(run_id)
        if run.version != expected_version:
            await self._complete_error(
                scope,
                idempotency_key,
                RunVersionConflict.code.value,
                run_id=run.id,
            )
            raise RunVersionConflict("run version conflict")

        active = self._active_control.request_cancel(run_id, reason)
        if active is not None:
            await active.done.wait()
            if active.error is not None:
                raise active.error
            if active.result is None:
                raise RunNotResumable("active run has no result")
            result = active.result
        else:
            result = await self._cancel_without_active(
                run,
                reason=reason,
            )

        await self._complete_run_operation(
            scope,
            idempotency_key,
            result,
        )
        return RunOperationResult(run=result, replayed=False)

    async def resume(
        self,
        run_id: UUID,
        *,
        expected_version: int,
        idempotency_key: str,
    ) -> RunOperationResult:
        validate_idempotency_key(idempotency_key)
        scope = f"RESUME_RUN:{run_id}"
        request_hash = canonical_request_hash(
            {
                "run_id": str(run_id),
                "expected_version": expected_version,
            }
        )
        claim = await self._idempotency_store.claim(
            scope,
            idempotency_key,
            request_hash,
            now=self._clock(),
        )
        replayed = self._replay_result(claim)
        if replayed is not None:
            return replayed

        run = await self._require_run(run_id)
        if run.version != expected_version:
            await self._complete_error(
                scope,
                idempotency_key,
                RunVersionConflict.code.value,
                run_id=run.id,
            )
            raise RunVersionConflict("run version conflict")
        if run.status is not RunStatus.RUNNING:
            await self._complete_error(
                scope,
                idempotency_key,
                RunNotResumable.code.value,
                run_id=run.id,
            )
            raise RunNotResumable("run is not resumable")
        if self._recovery_factory is None:
            raise RunNotResumable("recovery is not configured")

        cancellation = CancellationSignal()
        active: ActiveExecution | None = None
        try:
            active = self._active_control.register(run.id, cancellation)
            execution = await self._execution_factory.restore(
                run,
                cancellation=cancellation,
            )
            recovery = self._recovery_factory(execution)
            result = await recovery.resume(
                run.id,
                self._id_factory(),
                lease_ttl_seconds=self._lease_ttl_seconds,
            )
            result = await self._save_latest(result)
            if result.status in TERMINAL_STATUSES:
                result = await self._cleanup_workspace(execution, result)
            await self._complete_run_operation(scope, idempotency_key, result)
            active.complete(result)
            return RunOperationResult(run=result, replayed=False)
        except Exception as exc:
            if active is not None:
                active.fail(exc)
            raise
        finally:
            if active is not None:
                self._active_control.unregister(run.id)

    async def _cancel_without_active(
        self,
        run: AgentRun,
        *,
        reason: str,
    ) -> AgentRun:
        if run.status in TERMINAL_STATUSES:
            return run
        lease = await self._lease_store.acquire(
            run.id,
            self._id_factory(),
            now=self._clock(),
            ttl_seconds=self._lease_ttl_seconds,
        )
        if lease is None:
            raise RunLeaseConflict("run lease is already held")
        try:
            current = await self._require_run(run.id)
            if current.status in TERMINAL_STATUSES:
                return current
            latest_sequence = await self._latest_sequence(run.id)
            journal = EventJournal(
                run_id=run.id,
                event_store=self._event_store,
                clock=self._clock,
                id_factory=self._id_factory,
                start_sequence=latest_sequence,
            )
            cancelled = transition_run(
                current,
                RunStatus.CANCELLED,
                at=self._clock(),
                expected_version=current.version,
            )
            await journal.append(
                EventType.RUN_CANCELLED,
                RunCancelledPayload(reason=reason, cancelled_by="operator"),
            )
            cancelled = cancelled.model_copy(update={"last_event_sequence": journal.last_sequence})
            await self._run_store.save(cancelled, expected_version=current.version)
            try:
                execution = await self._execution_factory.restore(
                    cancelled,
                    cancellation=CancellationSignal(),
                )
            except Exception:
                failed_ref = _destroyed_workspace(
                    cancelled.workspace_ref,
                    WorkspaceState.FAILED,
                )
                failed = record_workspace_cleanup(
                    cancelled,
                    failed_ref,
                    at=self._clock(),
                    expected_version=cancelled.version,
                )
                await self._run_store.save(failed, expected_version=cancelled.version)
                return failed
            return await self._cleanup_workspace(execution, cancelled)
        finally:
            await self._lease_store.release(lease)

    async def _latest_sequence(self, run_id: UUID) -> int:
        after = 0
        while True:
            events = await self._event_store.list_events(
                run_id,
                after_sequence=after,
                limit=100,
            )
            if not events:
                return after
            after = events[-1].sequence
            if len(events) < 100:
                return after

    async def _load_events(self, run_id: UUID) -> tuple[AgentEvent, ...]:
        events: list[AgentEvent] = []
        after = 0
        while True:
            page = await self._event_store.list_events(
                run_id,
                after_sequence=after,
                limit=100,
            )
            if not page:
                return tuple(events)
            events.extend(page)
            after = page[-1].sequence
            if len(page) < 100:
                return tuple(events)

    async def _load_context_summary(
        self,
        run_id: UUID,
        artifact_id: UUID | None,
        *,
        source_observation_count: int,
    ) -> ContextSummary | None:
        if artifact_id is None:
            return None
        reference = next(
            (
                item
                for item in await self._artifact_store.list(run_id)
                if item.artifact_id == artifact_id
            ),
            None,
        )
        if reference is None or reference.kind is not ArtifactKind.SUMMARY:
            return None
        content = await self._artifact_store.get(reference)
        text = content.decode("utf-8")
        return ContextSummary(
            text=text,
            source_observation_count=source_observation_count,
            estimated_input_tokens=TokenEstimator().estimate_text(text),
        )

    async def _complete_run_operation(
        self,
        scope: str,
        key: str,
        run: AgentRun,
    ) -> None:
        await self._idempotency_store.complete(
            scope,
            key,
            run_id=run.id,
            result_json=run.model_dump(mode="json", exclude_computed_fields=True),
            error_code=run.failure_code.value if run.failure_code is not None else None,
            now=self._clock(),
        )

    async def _complete_error(
        self,
        scope: str,
        key: str,
        error_code: str,
        *,
        run_id: UUID,
    ) -> None:
        await self._idempotency_store.complete(
            scope,
            key,
            run_id=run_id,
            result_json=None,
            error_code=error_code,
            now=self._clock(),
        )

    async def _renew_lease(
        self,
        lease: RunLease,
        cancellation: CancellationSignal,
    ) -> None:
        interval = self._heartbeat_interval_seconds or max(self._lease_ttl_seconds / 3, 0.1)
        while True:
            await asyncio.sleep(interval)
            if not await self._lease_store.renew(
                lease,
                now=self._clock(),
                ttl_seconds=self._lease_ttl_seconds,
            ):
                cancellation.request("lease_lost")
                return

    async def _require_run(self, run_id: UUID) -> AgentRun:
        run = await self._run_store.get(run_id)
        if run is None:
            raise RunNotFound("run was not found")
        return run

    async def _replay_start_result(
        self,
        claim: IdempotencyClaim,
    ) -> RunOperationResult | None:
        if claim.decision is IdempotencyDecision.CONFLICT:
            raise IdempotencyKeyConflict("idempotency key conflicts with an earlier request")
        if claim.decision is IdempotencyDecision.IN_PROGRESS:
            raise IdempotencyInProgress("idempotency operation is still in progress")
        if claim.decision is not IdempotencyDecision.REPLAY:
            return None
        if claim.result_json is None:
            if claim.error_code is not None:
                raise IdempotencyKeyConflict(claim.error_code)
            raise IdempotencyInProgress("idempotency operation has no result")

        initial = AgentRun.model_validate(claim.result_json)
        current = await self._run_store.get(initial.id)
        return RunOperationResult(run=current or initial, replayed=True)

    def _replay_result(self, claim: IdempotencyClaim) -> RunOperationResult | None:
        if claim.decision is IdempotencyDecision.CONFLICT:
            raise IdempotencyKeyConflict("idempotency key conflicts with an earlier request")
        if claim.decision is IdempotencyDecision.IN_PROGRESS:
            raise IdempotencyInProgress("idempotency operation is still in progress")
        if claim.decision is IdempotencyDecision.REPLAY:
            if claim.result_json is None:
                if claim.error_code is not None:
                    raise IdempotencyKeyConflict(claim.error_code)
                raise IdempotencyInProgress("idempotency operation has no result")
            return RunOperationResult(
                run=AgentRun.model_validate(claim.result_json),
                replayed=True,
            )
        return None

    async def _fail_unexpected(self, run_id: UUID) -> AgentRun:
        current = await self._require_run(run_id)
        if current.status in TERMINAL_STATUSES:
            return current
        latest_sequence = await self._latest_sequence(run_id)
        journal = EventJournal(
            run_id=run_id,
            event_store=self._event_store,
            clock=self._clock,
            id_factory=self._id_factory,
            start_sequence=latest_sequence,
        )
        failed = transition_run(
            current,
            RunStatus.FAILED,
            at=self._clock(),
            expected_version=current.version,
            failure_code=ErrorCode.INTERNAL_ERROR,
        )
        await journal.append(
            EventType.RUN_FAILED,
            RunFailedPayload(
                error_code=ErrorCode.INTERNAL_ERROR,
                summary="background execution failed",
            ),
        )
        failed = failed.model_copy(update={"last_event_sequence": journal.last_sequence})
        await self._run_store.save(failed, expected_version=current.version)
        return failed

    async def _save_latest(self, run: AgentRun) -> AgentRun:
        current = await self._run_store.get(run.id)
        if current is None:
            await self._run_store.save(run, expected_version=None)
        elif run.version > current.version:
            await self._run_store.save(run, expected_version=current.version)
        return run

    async def _cleanup_workspace(
        self,
        execution: RunExecution,
        run: AgentRun,
    ) -> AgentRun:
        target = WorkspaceState.DESTROYED
        try:
            await execution.workspace_runtime.destroy(execution.workspace_ref)
        except Exception:
            target = WorkspaceState.FAILED
        cleaned_ref = _destroyed_workspace(run.workspace_ref, target)
        cleaned = record_workspace_cleanup(
            run,
            cleaned_ref,
            at=self._clock(),
            expected_version=run.version,
        )
        current = await self._run_store.get(cleaned.id)
        expected = current.version if current is not None else None
        await self._run_store.save(cleaned, expected_version=expected)
        return cleaned


def validate_idempotency_key(value: str) -> None:
    if not 16 <= len(value) <= 128 or any(not 32 <= ord(char) <= 126 for char in value):
        raise IdempotencyKeyInvalid(
            "idempotency key must contain 16 to 128 printable ASCII characters"
        )


def _command_payload(command: CreateRunCommand) -> dict[str, Any]:
    return {
        "repository": {
            "kind": command.repository.kind.value,
            "fixture_id": command.repository.fixture_id,
            "path": command.repository.path,
        },
        "task": command.task,
        "base_commit": command.base_commit,
        "test_command": list(command.test_command),
        "allowed_paths": list(command.allowed_paths),
        "budget": command.budget.model_dump(mode="json"),
        "provider_profile": command.provider_profile,
    }


def repository_ref_for(repository: RepositorySelection) -> str:
    if repository.kind is RepositoryKind.FIXTURE and repository.fixture_id is not None:
        return repository.fixture_id
    if repository.kind is RepositoryKind.LOCAL_PATH and repository.path is not None:
        return f"local-path:{repository.path}"
    raise ValueError("repository selection is invalid")


def _destroyed_workspace(
    workspace: WorkspaceRef,
    target: WorkspaceState,
) -> WorkspaceRef:
    stopping = transition_workspace(workspace, WorkspaceState.STOPPING)
    return transition_workspace(stopping, target)
