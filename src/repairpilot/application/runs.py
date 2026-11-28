from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any, Protocol
from uuid import UUID

from repairpilot.application.errors import (
    ArtifactNotFound,
    IdempotencyInProgress,
    IdempotencyKeyConflict,
    IdempotencyKeyInvalid,
    RunNotFound,
)
from repairpilot.application.execution import RunExecution, RunExecutionFactory
from repairpilot.application.idempotency import canonical_request_hash
from repairpilot.domain.artifacts import ArtifactRef
from repairpilot.domain.budgets import RunBudget
from repairpilot.domain.enums import WorkspaceState
from repairpilot.domain.errors import RunLeaseConflict
from repairpilot.domain.events import AgentEvent
from repairpilot.domain.run import (
    TERMINAL_STATUSES,
    AgentRun,
    RunSpec,
    new_run,
    record_workspace_cleanup,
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
from repairpilot.ports.run_store import RunStore
from repairpilot.runtime.cancellation import CancellationSignal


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


class ActiveRunControl(Protocol):
    def register(self, run_id: UUID, cancellation: CancellationSignal) -> None: ...

    def unregister(self, run_id: UUID) -> None: ...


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
        clock: Callable[[], datetime],
        id_factory: Callable[[], UUID],
        lease_ttl_seconds: int = 60,
    ) -> None:
        self._run_store = run_store
        self._event_store = event_store
        self._lease_store = lease_store
        self._artifact_store = artifact_store
        self._idempotency_store = idempotency_store
        self._execution_factory = execution_factory
        self._clock = clock
        self._id_factory = id_factory
        self._lease_ttl_seconds = lease_ttl_seconds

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
                    repo_ref=_repo_ref(command.repository),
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
            return RunOperationResult(run=result, replayed=False)
        except Exception as exc:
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

    async def get(self, run_id: UUID) -> AgentRun:
        return await self._require_run(run_id)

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

    async def _require_run(self, run_id: UUID) -> AgentRun:
        run = await self._run_store.get(run_id)
        if run is None:
            raise RunNotFound("run was not found")
        return run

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


def _repo_ref(repository: RepositorySelection) -> str:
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
