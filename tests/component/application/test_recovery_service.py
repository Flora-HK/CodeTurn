import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest

from repairpilot.application.recovery import RunRecoveryService
from repairpilot.domain.actions import ToolCallAction
from repairpilot.domain.artifacts import ArtifactRef
from repairpilot.domain.checkpoint import Checkpoint
from repairpilot.domain.enums import (
    ApprovalDecision,
    ArtifactKind,
    EventType,
    PolicyDecision,
    RunStatus,
)
from repairpilot.domain.errors import (
    RunLeaseConflict,
    RunNotResumable,
)
from repairpilot.domain.events import (
    ActionParsedPayload,
    ApprovalGrantedPayload,
    ApprovalRequestedPayload,
    PolicyDecidedPayload,
    RunCreatedPayload,
)
from repairpilot.domain.lease import RunLease
from repairpilot.domain.run import AgentRun, transition_run
from repairpilot.domain.tooling import arguments_digest
from repairpilot.domain.workspace import WorkspaceRef, WorkspaceSpec
from repairpilot.ports.run_store import RunCursor, RunPage
from repairpilot.runtime.event_journal import EventJournal
from repairpilot.runtime.loop_state import LoopState
from tests.component.runtime.fakes import InMemoryEventStore
from tests.support.factories import make_run

NOW = datetime(2026, 11, 28, 12, tzinfo=UTC)
OWNER_ID = UUID(int=5_001)


class FakeRunStore:
    def __init__(self, run: AgentRun | None) -> None:
        self.run = run
        self.saved: list[AgentRun] = []

    async def save(self, run: AgentRun, *, expected_version: int | None) -> None:
        _ = expected_version
        self.run = run
        self.saved.append(run)

    async def get(self, run_id: UUID) -> AgentRun | None:
        return self.run if self.run is not None and self.run.id == run_id else None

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
    def __init__(self, acquired: bool = True, renew_result: bool = True) -> None:
        self.acquired = acquired
        self.renew_result = renew_result
        self.renew_count = 0
        self.released: list[RunLease] = []

    async def acquire(
        self,
        run_id: UUID,
        owner_id: UUID,
        *,
        now: datetime,
        ttl_seconds: int,
    ) -> RunLease | None:
        if not self.acquired:
            return None
        return RunLease(
            run_id=run_id,
            owner_id=owner_id,
            expires_at=now + timedelta(seconds=ttl_seconds),
        )

    async def renew(
        self,
        lease: RunLease,
        *,
        now: datetime,
        ttl_seconds: int,
    ) -> bool:
        _ = lease, now, ttl_seconds
        self.renew_count += 1
        return self.renew_result

    async def release(self, lease: RunLease) -> None:
        self.released.append(lease)


class FakeWorkspaceRuntime:
    def __init__(self) -> None:
        self.attached: list[WorkspaceRef] = []

    async def create(self, spec: WorkspaceSpec) -> WorkspaceRef:
        _ = spec
        raise NotImplementedError

    async def attach(self, workspace: WorkspaceRef) -> WorkspaceRef:
        self.attached.append(workspace)
        return workspace

    async def destroy(self, workspace: WorkspaceRef) -> None:
        _ = workspace


class FakeArtifactStore:
    async def put(
        self,
        run_id: UUID,
        kind: ArtifactKind,
        media_type: str,
        content: bytes,
    ) -> ArtifactRef:
        _ = run_id, kind, media_type, content
        raise NotImplementedError

    async def get(self, artifact: ArtifactRef) -> bytes:
        _ = artifact
        return b""

    async def list(self, run_id: UUID) -> tuple[ArtifactRef, ...]:
        _ = run_id
        return ()


class FakeLoop:
    def __init__(self, delay: float = 0) -> None:
        self.delay = delay
        self.states: list[tuple[AgentRun, LoopState]] = []
        self.approval_states: list[tuple[AgentRun, LoopState]] = []

    async def resume(
        self,
        run: AgentRun,
        state: LoopState,
        *,
        next_checkpoint_version: int | None = None,
    ) -> AgentRun:
        _ = next_checkpoint_version
        self.states.append((run, state))
        if self.delay:
            await asyncio.sleep(self.delay)
        return run

    async def resume_after_approval(
        self,
        run: AgentRun,
        state: LoopState,
        *,
        next_checkpoint_version: int | None = None,
    ) -> AgentRun:
        _ = next_checkpoint_version
        self.approval_states.append((run, state))
        return run


async def recovery_fixture() -> tuple[
    AgentRun,
    Checkpoint,
    InMemoryEventStore,
    FakeRunStore,
]:
    created = make_run()
    store = InMemoryEventStore()
    ids = iter(UUID(int=5_100 + index) for index in range(20))
    journal = EventJournal(
        run_id=created.id,
        event_store=store,
        clock=lambda: NOW,
        id_factory=lambda: next(ids),
    )
    await journal.append(
        repairpilot_event_type(),
        RunCreatedPayload(spec=created.spec, budget=created.budget),
    )
    await journal.append(
        repairpilot_run_started_type(),
        repairpilot_empty_payload(),
    )
    running = transition_run(
        created,
        RunStatus.RUNNING,
        at=NOW,
        expected_version=created.version,
    ).model_copy(update={"last_event_sequence": 2})
    checkpoint = Checkpoint(
        checkpoint_id=UUID(int=5_200),
        run_id=running.id,
        version=1,
        last_event_sequence=2,
        next_step=1,
        workspace_ref=running.workspace_ref,
        created_at=NOW,
    )
    await store.save_checkpoint(checkpoint)
    return running, checkpoint, store, FakeRunStore(running)


def repairpilot_event_type():
    from repairpilot.domain.enums import EventType

    return EventType.RUN_CREATED


def repairpilot_run_started_type():
    from repairpilot.domain.enums import EventType

    return EventType.RUN_STARTED


def repairpilot_empty_payload():
    from repairpilot.domain.events import EmptyPayload

    return EmptyPayload()


def service_for(
    run_store: FakeRunStore,
    event_store: InMemoryEventStore,
    lease_store: FakeLeaseStore,
    workspace_runtime: FakeWorkspaceRuntime,
    loop: FakeLoop,
) -> RunRecoveryService:
    return RunRecoveryService(
        run_store=run_store,
        event_store=event_store,
        lease_store=lease_store,
        workspace_runtime=workspace_runtime,
        artifact_store=FakeArtifactStore(),
        loop=loop,
        clock=lambda: NOW,
        id_factory=lambda: UUID(int=5_300),
        heartbeat_interval_seconds=0.01,
    )


def test_lease_conflict_prevents_workspace_and_provider_calls() -> None:
    async def scenario() -> None:
        running, _checkpoint, store, run_store = await recovery_fixture()
        workspace = FakeWorkspaceRuntime()
        loop = FakeLoop()
        service = service_for(
            run_store,
            store,
            FakeLeaseStore(acquired=False),
            workspace,
            loop,
        )

        with pytest.raises(RunLeaseConflict):
            await service.resume(running.id, OWNER_ID)
        assert workspace.attached == []
        assert loop.states == []

    asyncio.run(scenario())


def test_missing_checkpoint_returns_not_resumable() -> None:
    async def scenario() -> None:
        run = make_run()
        running = transition_run(run, RunStatus.RUNNING, at=NOW, expected_version=run.version)
        service = service_for(
            FakeRunStore(running),
            InMemoryEventStore(),
            FakeLeaseStore(),
            FakeWorkspaceRuntime(),
            FakeLoop(),
        )
        with pytest.raises(RunNotResumable):
            await service.resume(running.id, OWNER_ID)

    asyncio.run(scenario())


def test_recovery_attaches_workspace_and_appends_run_resumed() -> None:
    async def scenario() -> None:
        running, _checkpoint, store, run_store = await recovery_fixture()
        workspace = FakeWorkspaceRuntime()
        loop = FakeLoop()
        service = service_for(
            run_store,
            store,
            FakeLeaseStore(),
            workspace,
            loop,
        )

        result = await service.resume(running.id, OWNER_ID)
        events = await store.list_events(running.id)

        assert result.id == running.id
        assert workspace.attached == [running.workspace_ref]
        assert events[-1].type == "RUN_RESUMED"
        assert events[-1].sequence == 3
        assert loop.states[0][0].last_event_sequence == 3

    asyncio.run(scenario())


def test_recovery_uses_approval_continuation_after_persisted_grant() -> None:
    async def scenario() -> None:
        running, _checkpoint, store, run_store = await recovery_fixture()
        action = ToolCallAction(
            tool_name="run_tests",
            arguments={"targets": ["tests/test_value.py"]},
            reason="verify",
        )
        call_id = UUID(int=5_401)
        request_id = UUID(int=5_402)
        ids = iter(UUID(int=5_500 + index) for index in range(20))
        journal = EventJournal(
            run_id=running.id,
            event_store=store,
            clock=lambda: NOW,
            id_factory=lambda: next(ids),
            start_sequence=2,
        )
        await journal.append(
            EventType.ACTION_PARSED,
            ActionParsedPayload(step=1, action=action),
        )
        await journal.append(
            EventType.POLICY_DECIDED,
            PolicyDecidedPayload(
                tool_call_id=call_id,
                tool_name=action.tool_name,
                decision=PolicyDecision.ASK,
                reason_code="ASK",
            ),
        )
        await journal.append(
            EventType.APPROVAL_REQUESTED,
            ApprovalRequestedPayload(
                approval_request_id=request_id,
                tool_call_id=call_id,
                tool_name=action.tool_name,
                arguments_digest=arguments_digest(action.arguments),
                reason=action.reason,
            ),
        )
        await journal.append(
            EventType.APPROVAL_GRANTED,
            ApprovalGrantedPayload(
                tool_call_id=call_id,
                decision_reason="approved",
            ),
        )
        running = running.model_copy(update={"last_event_sequence": journal.last_sequence})
        run_store.run = running
        loop = FakeLoop()
        service = service_for(
            run_store,
            store,
            FakeLeaseStore(),
            FakeWorkspaceRuntime(),
            loop,
        )

        await service.resume(running.id, OWNER_ID)

        assert loop.states == []
        assert len(loop.approval_states) == 1
        pending = loop.approval_states[0][1].pending_approval
        assert pending is not None
        assert pending.decision is ApprovalDecision.APPROVE

    asyncio.run(scenario())


def test_heartbeat_renews_lease_while_loop_runs() -> None:
    async def scenario() -> None:
        running, _checkpoint, store, run_store = await recovery_fixture()
        leases = FakeLeaseStore()
        service = service_for(
            run_store,
            store,
            leases,
            FakeWorkspaceRuntime(),
            FakeLoop(delay=0.04),
        )

        await service.resume(running.id, OWNER_ID)
        assert leases.renew_count >= 1
        assert len(leases.released) == 1

    asyncio.run(scenario())


def test_renewal_failure_stops_loop_with_lease_conflict() -> None:
    async def scenario() -> None:
        running, _checkpoint, store, run_store = await recovery_fixture()
        leases = FakeLeaseStore(renew_result=False)
        service = service_for(
            run_store,
            store,
            leases,
            FakeWorkspaceRuntime(),
            FakeLoop(delay=0.2),
        )

        with pytest.raises(RunLeaseConflict):
            await service.resume(running.id, OWNER_ID)
        assert len(leases.released) == 1

    asyncio.run(scenario())


def test_terminal_run_is_rejected_without_lease() -> None:
    async def scenario() -> None:
        run = make_run()
        cancelled = transition_run(run, RunStatus.CANCELLED, at=NOW, expected_version=run.version)
        leases = FakeLeaseStore()
        service = service_for(
            FakeRunStore(cancelled),
            InMemoryEventStore(),
            leases,
            FakeWorkspaceRuntime(),
            FakeLoop(),
        )

        with pytest.raises(RunNotResumable):
            await service.resume(cancelled.id, OWNER_ID)
        assert leases.released == []

    asyncio.run(scenario())
