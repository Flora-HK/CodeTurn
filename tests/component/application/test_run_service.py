import asyncio
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

import pytest

from repairpilot.application.errors import (
    ArtifactNotFound,
    IdempotencyKeyConflict,
    RunNotFound,
)
from repairpilot.application.execution import ActiveRunControl, RunTaskManager
from repairpilot.application.runs import (
    CreateRunCommand,
    RepositoryKind,
    RepositorySelection,
    RunExecution,
    RunService,
)
from repairpilot.domain.artifacts import ArtifactRef
from repairpilot.domain.budgets import RunBudget
from repairpilot.domain.checkpoint import Checkpoint
from repairpilot.domain.enums import (
    AcceptanceKind,
    ArtifactKind,
    RunStatus,
    WorkspaceKind,
    WorkspaceState,
)
from repairpilot.domain.enums import TestStatus as RunTestStatus
from repairpilot.domain.errors import ErrorCode
from repairpilot.domain.events import AgentEvent
from repairpilot.domain.lease import RunLease
from repairpilot.domain.run import AgentRun, ApprovalRequest, RunOutcome, transition_run
from repairpilot.domain.workspace import WorkspaceRef
from repairpilot.ports.idempotency_store import IdempotencyClaim, IdempotencyDecision
from repairpilot.ports.run_store import RunCursor, RunPage
from repairpilot.runtime.cancellation import CancellationSignal
from tests.support.factories import make_run

NOW = datetime(2026, 11, 28, 12, tzinfo=UTC)
RUN_ID = UUID(int=8_001)
WORKSPACE_ID = UUID(int=8_002)
OWNER_ID = UUID(int=8_003)


class FakeRunStore:
    def __init__(self) -> None:
        self.run: AgentRun | None = None

    async def save(self, run: AgentRun, *, expected_version: int | None) -> None:
        if expected_version is not None and (
            self.run is None or self.run.version != expected_version
        ):
            raise AssertionError("unexpected run version")
        self.run = run

    async def get(self, run_id: UUID) -> AgentRun | None:
        if self.run is not None and self.run.id == run_id:
            return self.run
        return None

    async def list_runs(
        self,
        *,
        status: RunStatus | None,
        limit: int,
        cursor: RunCursor | None,
    ) -> RunPage:
        _ = status, limit, cursor
        return RunPage(items=(), next_cursor=None)


class FakeLeaseStore:
    def __init__(self) -> None:
        self.released: list[RunLease] = []

    async def acquire(
        self,
        run_id: UUID,
        owner_id: UUID,
        *,
        now: datetime,
        ttl_seconds: int,
    ) -> RunLease:
        _ = ttl_seconds
        return RunLease(run_id=run_id, owner_id=owner_id, expires_at=now)

    async def release(self, lease: RunLease) -> None:
        self.released.append(lease)

    async def renew(
        self,
        lease: RunLease,
        *,
        now: datetime,
        ttl_seconds: int,
    ) -> bool:
        _ = lease, now, ttl_seconds
        return True


class FakeWorkspaceRuntime:
    def __init__(self) -> None:
        self.destroyed: list[WorkspaceRef] = []

    async def create(self, spec: Any) -> WorkspaceRef:
        _ = spec
        return workspace()

    async def attach(self, workspace: WorkspaceRef) -> WorkspaceRef:
        return workspace

    async def destroy(self, workspace: WorkspaceRef) -> None:
        self.destroyed.append(workspace)


class CompletingLoop:
    def __init__(self, runtime: FakeWorkspaceRuntime) -> None:
        self.runtime = runtime
        self.calls = 0

    async def run(self, run: AgentRun) -> AgentRun:
        self.calls += 1
        running = transition_run(run, RunStatus.RUNNING, at=NOW, expected_version=run.version)
        return transition_run(
            running,
            RunStatus.COMPLETED,
            at=NOW,
            expected_version=running.version,
            outcome=RunOutcome(
                summary="verified",
                acceptance_kind=AcceptanceKind.NON_TEST,
                test_status=RunTestStatus.UNKNOWN,
            ),
        )

    async def resume(
        self,
        run: AgentRun,
        state: Any,
        *,
        next_checkpoint_version: int | None = None,
    ) -> AgentRun:
        raise NotImplementedError(run, state, next_checkpoint_version)


class WaitingLoop(CompletingLoop):
    async def run(self, run: AgentRun) -> AgentRun:
        self.calls += 1
        running = transition_run(run, RunStatus.RUNNING, at=NOW, expected_version=run.version)
        approval = ApprovalRequest(
            request_id=UUID(int=8_010),
            tool_call_id=UUID(int=8_011),
            tool_name="apply_patch",
            arguments_digest="0" * 64,
            reason="approval required",
            requested_at=NOW,
        )
        return transition_run(
            running,
            RunStatus.WAITING_APPROVAL,
            at=NOW,
            expected_version=running.version,
            pending_approval=approval,
        )


class FailingLoop(CompletingLoop):
    async def run(self, run: AgentRun) -> AgentRun:
        _ = run
        self.calls += 1
        raise RuntimeError("background execution failed")


class BlockingLoop(CompletingLoop):
    def __init__(self, runtime: FakeWorkspaceRuntime) -> None:
        super().__init__(runtime)
        self.started = asyncio.Event()

    async def run(self, run: AgentRun) -> AgentRun:
        _ = run
        self.calls += 1
        self.started.set()
        await asyncio.Event().wait()
        raise AssertionError("unreachable")


class FakeExecutionFactory:
    def __init__(self) -> None:
        self.runtime = FakeWorkspaceRuntime()
        self.loop = CompletingLoop(self.runtime)
        self.start_calls = 0

    async def start(
        self,
        command: CreateRunCommand,
        *,
        cancellation: CancellationSignal,
    ) -> RunExecution:
        _ = command, cancellation
        self.start_calls += 1
        return RunExecution(
            workspace_ref=workspace(),
            workspace_runtime=self.runtime,
            loop=self.loop,
        )

    async def restore(
        self,
        run: AgentRun,
        *,
        cancellation: CancellationSignal,
    ) -> RunExecution:
        raise NotImplementedError(run, cancellation)


class FakeInMemoryEventStore:
    def __init__(self) -> None:
        self.events: dict[UUID, list[AgentEvent]] = {}

    async def list_events(
        self,
        run_id: UUID,
        *,
        after_sequence: int = 0,
        limit: int = 100,
    ) -> tuple[AgentEvent, ...]:
        return tuple(
            event for event in self.events.get(run_id, []) if event.sequence > after_sequence
        )[:limit]

    async def append(self, event: AgentEvent, *, expected_last_sequence: int) -> None:
        self.events.setdefault(event.run_id, []).append(event)

    async def latest_checkpoint(self, run_id: UUID) -> Checkpoint | None:
        _ = run_id
        return None

    async def save_checkpoint(self, checkpoint: Checkpoint) -> None:
        _ = checkpoint


class FakeArtifactStore:
    def __init__(self) -> None:
        self.refs: list[ArtifactRef] = []

    async def put(
        self,
        run_id: UUID,
        kind: ArtifactKind,
        media_type: str,
        content: bytes,
    ) -> ArtifactRef:
        raise NotImplementedError(run_id, kind, media_type, content)

    async def get(self, artifact: ArtifactRef) -> bytes:
        _ = artifact
        return b"content"

    async def list(self, run_id: UUID) -> tuple[ArtifactRef, ...]:
        return tuple(ref for ref in self.refs if ref.run_id == run_id)


class FakeIdempotencyStore:
    def __init__(self) -> None:
        self.rows: dict[tuple[str, str], dict[str, Any]] = {}

    async def claim(
        self,
        scope: str,
        key: str,
        request_hash: str,
        *,
        now: datetime,
    ) -> IdempotencyClaim:
        _ = now
        row = self.rows.get((scope, key))
        if row is None:
            self.rows[(scope, key)] = {"hash": request_hash, "completed": False}
            return IdempotencyClaim(IdempotencyDecision.CLAIMED)
        if row["hash"] != request_hash:
            return IdempotencyClaim(IdempotencyDecision.CONFLICT)
        if not row["completed"]:
            return IdempotencyClaim(IdempotencyDecision.IN_PROGRESS)
        return IdempotencyClaim(
            IdempotencyDecision.REPLAY,
            result_json=row["result_json"],
            error_code=row.get("error_code"),
        )

    async def complete(
        self,
        scope: str,
        key: str,
        *,
        run_id: UUID | None,
        result_json: dict[str, Any] | None,
        error_code: str | None,
        now: datetime,
    ) -> None:
        _ = run_id, now
        self.rows[(scope, key)].update(
            completed=True,
            result_json=result_json,
            error_code=error_code,
        )

    async def abandon(self, scope: str, key: str) -> None:
        self.rows.pop((scope, key), None)


def command() -> CreateRunCommand:
    return CreateRunCommand(
        repository=RepositorySelection(
            kind=RepositoryKind.FIXTURE,
            fixture_id="fixture-null-guard",
        ),
        task="fix the failing null check",
        base_commit="abc123",
        test_command=("pytest", "-q"),
        allowed_paths=(),
        budget=RunBudget(
            max_steps=4,
            max_tool_calls=4,
            max_input_tokens=10_000,
            max_output_tokens=2_000,
            max_cost_usd=Decimal("1.00"),
            max_wall_time_seconds=3_600,
            no_progress_limit=2,
        ),
        provider_profile="mock",
    )


def workspace() -> WorkspaceRef:
    return WorkspaceRef(
        workspace_id=WORKSPACE_ID,
        kind=WorkspaceKind.DOCKER,
        state=WorkspaceState.READY,
        base_commit="abc123",
        created_at=NOW,
    )


def service_for(
    *,
    recovery_factory: Any = None,
    shutdown_grace_seconds: float = 5.0,
) -> tuple[RunService, FakeRunStore, FakeExecutionFactory, FakeLeaseStore]:
    run_store = FakeRunStore()
    factory = FakeExecutionFactory()
    leases = FakeLeaseStore()
    active_control = ActiveRunControl()
    service = RunService(
        run_store=run_store,
        event_store=FakeInMemoryEventStore(),
        lease_store=leases,
        artifact_store=FakeArtifactStore(),
        idempotency_store=FakeIdempotencyStore(),
        execution_factory=factory,
        recovery_factory=recovery_factory,
        active_control=active_control,
        task_manager=RunTaskManager(
            active_control=active_control,
            shutdown_grace_seconds=shutdown_grace_seconds,
        ),
        clock=lambda: NOW,
        id_factory=iter(
            (
                RUN_ID,
                OWNER_ID,
                UUID(int=8_004),
                UUID(int=8_005),
                UUID(int=8_006),
            )
        ).__next__,
    )
    return service, run_store, factory, leases


def test_create_executes_synchronously_and_cleans_workspace() -> None:
    async def scenario() -> None:
        service, run_store, factory, leases = service_for()

        result = await service.create(command(), idempotency_key="create-key-00001")

        assert result.run.status is RunStatus.COMPLETED
        assert result.replayed is False
        assert result.run.workspace_ref.state is WorkspaceState.DESTROYED
        assert run_store.run == result.run
        assert factory.loop.calls == 1
        assert factory.runtime.destroyed
        assert leases.released[0].run_id == result.run.id

    asyncio.run(scenario())


def test_start_returns_persisted_created_run_before_loop_execution() -> None:
    async def scenario() -> None:
        service, run_store, factory, _ = service_for()

        started = await service.start(command(), idempotency_key="start-key-000001")

        assert started.replayed is False
        assert started.run.status is RunStatus.CREATED
        assert run_store.run == started.run
        assert factory.loop.calls == 0

        await service.shutdown()

        assert factory.loop.calls == 1
        assert run_store.run is not None
        assert run_store.run.status is RunStatus.COMPLETED

    asyncio.run(scenario())


def test_same_start_key_replays_current_run_without_second_execution() -> None:
    async def scenario() -> None:
        service, _, factory, _ = service_for()

        first = await service.start(command(), idempotency_key="start-key-replay")
        replay = await service.start(command(), idempotency_key="start-key-replay")

        assert replay.replayed is True
        assert replay.run.id == first.run.id
        assert factory.start_calls == 1

        await service.shutdown()

    asyncio.run(scenario())


def test_start_maps_background_exception_to_failed_run() -> None:
    async def scenario() -> None:
        service, run_store, factory, _ = service_for()
        factory.loop = FailingLoop(factory.runtime)

        started = await service.start(command(), idempotency_key="start-key-failure")
        await asyncio.sleep(0)
        assert factory.loop.calls == 1
        await service.shutdown()

        assert run_store.run is not None
        assert run_store.run.id == started.run.id
        assert run_store.run.status is RunStatus.FAILED
        assert run_store.run.failure_code is ErrorCode.INTERNAL_ERROR
        assert factory.runtime.destroyed

    asyncio.run(scenario())


def test_forced_shutdown_preserves_workspace_and_nonterminal_run() -> None:
    async def scenario() -> None:
        service, run_store, factory, leases = service_for(shutdown_grace_seconds=0.01)
        blocking_loop = BlockingLoop(factory.runtime)
        factory.loop = blocking_loop

        started = await service.start(command(), idempotency_key="start-key-shutdown")
        await blocking_loop.started.wait()
        await service.shutdown()

        assert run_store.run is not None
        assert run_store.run.id == started.run.id
        assert run_store.run.status is RunStatus.CREATED
        assert run_store.run.workspace_ref.state is WorkspaceState.READY
        assert factory.runtime.destroyed == []
        assert leases.released[0].run_id == started.run.id

    asyncio.run(scenario())


def test_start_task_registration_failure_cleans_workspace_once() -> None:
    async def scenario() -> None:
        service, run_store, factory, leases = service_for()
        await service.shutdown()

        with pytest.raises(RuntimeError, match="shutting down"):
            await service.start(command(), idempotency_key="start-key-registration")

        assert run_store.run is not None
        assert run_store.run.status is RunStatus.FAILED
        assert len(factory.runtime.destroyed) == 1
        assert leases.released[0].run_id == run_store.run.id

    asyncio.run(scenario())


def test_cancelled_start_abandons_in_progress_idempotency_claim() -> None:
    async def scenario() -> None:
        service, _, factory, _ = service_for()
        preparation_started = asyncio.Event()

        async def blocked_start(
            command: CreateRunCommand,
            *,
            cancellation: CancellationSignal,
        ) -> RunExecution:
            _ = command, cancellation
            preparation_started.set()
            await asyncio.Event().wait()
            raise AssertionError("unreachable")

        factory.start = blocked_start  # type: ignore[method-assign]
        task = asyncio.create_task(service.start(command(), idempotency_key="start-key-cancelled"))
        await preparation_started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

        store = service._idempotency_store  # pyright: ignore[reportPrivateUsage]
        assert isinstance(store, FakeIdempotencyStore)
        assert ("START_RUN", "start-key-cancelled") not in store.rows

    asyncio.run(scenario())


def test_same_create_key_replays_without_second_loop() -> None:
    async def scenario() -> None:
        service, _, factory, _ = service_for()

        first = await service.create(command(), idempotency_key="create-key-replay")
        replay = await service.create(command(), idempotency_key="create-key-replay")

        assert replay.replayed is True
        assert replay.run.id == first.run.id
        assert factory.start_calls == 1

    asyncio.run(scenario())


def test_create_key_conflict_prevents_execution() -> None:
    async def scenario() -> None:
        service, _, factory, _ = service_for()
        await service.create(command(), idempotency_key="create-key-conflict")

        changed = replace(command(), task="different task")
        with pytest.raises(IdempotencyKeyConflict):
            await service.create(changed, idempotency_key="create-key-conflict")

        assert factory.start_calls == 1

    asyncio.run(scenario())


def test_queries_reject_missing_run_and_artifact() -> None:
    async def scenario() -> None:
        service, run_store, _, _ = service_for()
        await run_store.save(make_run().model_copy(update={"id": RUN_ID}), expected_version=None)

        with pytest.raises(RunNotFound):
            await service.get(UUID(int=9_999))
        with pytest.raises(ArtifactNotFound):
            await service.read_artifact(RUN_ID, UUID(int=9_999))

    asyncio.run(scenario())


def test_queries_are_scoped_to_existing_run() -> None:
    async def scenario() -> None:
        service, run_store, _, _ = service_for()
        run = make_run().model_copy(update={"id": RUN_ID})
        await run_store.save(run, expected_version=None)

        assert await service.get(RUN_ID) == run
        assert await service.list_events(RUN_ID, after_sequence=0, limit=100) == ()
        assert await service.list_artifacts(RUN_ID) == ()

    asyncio.run(scenario())


def test_create_releases_lease_when_factory_fails() -> None:
    async def scenario() -> None:
        service, _, factory, leases = service_for()

        async def fail(
            command: CreateRunCommand,
            *,
            cancellation: CancellationSignal,
        ) -> RunExecution:
            _ = command, cancellation
            raise RuntimeError("factory failed")

        factory.start = fail  # type: ignore[method-assign]
        with pytest.raises(RuntimeError, match="factory failed"):
            await service.create(command(), idempotency_key="create-key-failure")

        assert leases.released == []

    asyncio.run(scenario())


def test_nonterminal_run_retains_workspace() -> None:
    async def scenario() -> None:
        service, _, factory, leases = service_for()
        factory.loop = WaitingLoop(factory.runtime)

        result = await service.create(command(), idempotency_key="create-key-waiting")

        assert result.run.status is RunStatus.WAITING_APPROVAL
        assert factory.runtime.destroyed == []
        assert leases.released[0].run_id == result.run.id

    asyncio.run(scenario())
