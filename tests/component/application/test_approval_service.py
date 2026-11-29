import asyncio
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import pytest

from repairpilot.application.errors import ApprovalNotPending
from repairpilot.application.execution import ActiveRunControl, RunTaskManager
from repairpilot.application.runs import RunExecution, RunService
from repairpilot.domain.actions import ToolCallAction
from repairpilot.domain.checkpoint import Checkpoint
from repairpilot.domain.enums import (
    AcceptanceKind,
    ApprovalDecision,
    EventType,
    PolicyDecision,
    RunStatus,
)
from repairpilot.domain.enums import TestStatus as RunTestStatus
from repairpilot.domain.errors import RunVersionConflict
from repairpilot.domain.events import (
    ActionParsedPayload,
    ApprovalRequestedPayload,
    EmptyPayload,
    PolicyDecidedPayload,
    RunCreatedPayload,
)
from repairpilot.domain.run import (
    AgentRun,
    ApprovalRequest,
    RunOutcome,
    transition_run,
)
from repairpilot.domain.tooling import arguments_digest
from repairpilot.runtime.cancellation import CancellationSignal
from repairpilot.runtime.event_journal import EventJournal
from repairpilot.runtime.loop_state import LoopState
from tests.component.runtime.fakes import InMemoryEventStore
from tests.support.factories import make_run

NOW = datetime(2026, 11, 29, 13, tzinfo=UTC)
RUN_ID = UUID("00000000-0000-4000-8000-000000000100")
WORKSPACE_ID = UUID("00000000-0000-4000-8000-000000000101")
OWNER_ID = UUID(int=7_003)
CALL_ID = UUID(int=7_004)
REQUEST_ID = UUID(int=7_005)


def incrementing_ids() -> Callable[[], UUID]:
    value = 7_100

    def next_id() -> UUID:
        nonlocal value
        value += 1
        return UUID(int=value)

    return next_id


class ApprovalRunStore:
    def __init__(self, run: AgentRun) -> None:
        self.run = run

    async def save(self, run: AgentRun, *, expected_version: int | None) -> None:
        if expected_version is not None and self.run.version != expected_version:
            raise AssertionError("unexpected run version")
        self.run = run

    async def get(self, run_id: UUID) -> AgentRun | None:
        return self.run if self.run.id == run_id else None

    async def list_runs(self, *, status: Any, limit: int, cursor: Any):
        from repairpilot.ports.run_store import RunPage

        _ = status, limit, cursor
        return RunPage(items=(), next_cursor=None)


class ApprovalLeaseStore:
    def __init__(self) -> None:
        self.released: list[UUID] = []

    async def acquire(
        self,
        run_id: UUID,
        owner_id: UUID,
        *,
        now: datetime,
        ttl_seconds: int,
    ):
        _ = owner_id, ttl_seconds
        from repairpilot.domain.lease import RunLease

        return RunLease(run_id=run_id, owner_id=UUID(int=7_900), expires_at=now)

    async def release(self, lease: Any) -> None:
        self.released.append(lease.run_id)

    async def renew(self, lease: Any, *, now: datetime, ttl_seconds: int) -> bool:
        _ = lease, now, ttl_seconds
        return True


class ApprovalRuntime:
    def __init__(self) -> None:
        self.attached = 0
        self.destroyed = 0

    async def create(self, spec: Any) -> Any:
        raise AssertionError(spec)

    async def attach(self, workspace: Any) -> Any:
        self.attached += 1
        return workspace

    async def destroy(self, workspace: Any) -> None:
        _ = workspace
        self.destroyed += 1


class ApprovalLoop:
    def __init__(self) -> None:
        self.states: list[LoopState] = []

    async def run(self, run: AgentRun) -> AgentRun:
        raise AssertionError(run)

    async def resume(self, run: AgentRun, state: LoopState, **kwargs: Any) -> AgentRun:
        raise AssertionError((run, state, kwargs))

    async def resume_after_approval(
        self,
        run: AgentRun,
        state: LoopState,
        *,
        next_checkpoint_version: int | None = None,
    ) -> AgentRun:
        _ = next_checkpoint_version
        self.states.append(state)
        return transition_run(
            run,
            RunStatus.COMPLETED,
            at=NOW,
            expected_version=run.version,
            outcome=RunOutcome(
                summary="approval continuation completed",
                acceptance_kind=AcceptanceKind.NON_TEST,
                test_status=RunTestStatus.UNKNOWN,
            ),
        )


class ApprovalExecutionFactory:
    def __init__(self) -> None:
        self.runtime = ApprovalRuntime()
        self.loop = ApprovalLoop()
        self.restored = 0

    async def start(
        self,
        command: Any,
        *,
        cancellation: CancellationSignal,
    ) -> RunExecution:
        raise AssertionError((command, cancellation))

    async def restore(
        self,
        run: AgentRun,
        *,
        cancellation: CancellationSignal,
    ) -> RunExecution:
        _ = cancellation
        self.restored += 1
        return RunExecution(
            workspace_ref=run.workspace_ref,
            workspace_runtime=self.runtime,
            loop=self.loop,
        )


class ApprovalArtifactStore:
    async def put(self, *args: Any, **kwargs: Any) -> Any:
        raise AssertionError((args, kwargs))

    async def get(self, artifact: Any) -> bytes:
        raise AssertionError(artifact)

    async def list(self, run_id: UUID) -> tuple[Any, ...]:
        _ = run_id
        return ()


class ApprovalIdempotencyStore:
    def __init__(self) -> None:
        self.results: dict[tuple[str, str], dict[str, Any]] = {}

    async def claim(
        self,
        scope: str,
        key: str,
        request_hash: str,
        *,
        now: datetime,
    ):
        _ = request_hash, now
        from repairpilot.ports.idempotency_store import (
            IdempotencyClaim,
            IdempotencyDecision,
        )

        result = self.results.get((scope, key))
        if result is None:
            self.results[(scope, key)] = {}
            return IdempotencyClaim(IdempotencyDecision.CLAIMED)
        return IdempotencyClaim(IdempotencyDecision.REPLAY, result_json=result)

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
        _ = run_id, error_code, now
        self.results[(scope, key)] = result_json or {}

    async def abandon(self, scope: str, key: str) -> None:
        self.results.pop((scope, key), None)


async def approval_fixture() -> tuple[
    RunService,
    ApprovalRunStore,
    ApprovalExecutionFactory,
    ApprovalLeaseStore,
    InMemoryEventStore,
    ApprovalIdempotencyStore,
]:
    base = make_run()
    action = ToolCallAction(
        tool_name="run_tests",
        arguments={"targets": ["tests/test_value.py"], "timeout_seconds": 120},
        reason="verify fix",
    )
    event_store = InMemoryEventStore()
    ids = incrementing_ids()
    journal = EventJournal(
        run_id=base.id,
        event_store=event_store,
        clock=lambda: NOW,
        id_factory=ids,
    )
    await journal.append(
        EventType.RUN_CREATED,
        RunCreatedPayload(spec=base.spec, budget=base.budget),
    )
    await journal.append(EventType.RUN_STARTED, EmptyPayload())
    checkpoint = Checkpoint(
        checkpoint_id=next(iter([UUID(int=7_800)])),
        run_id=base.id,
        version=1,
        last_event_sequence=2,
        next_step=1,
        workspace_ref=base.workspace_ref,
        created_at=NOW,
    )
    await event_store.save_checkpoint(checkpoint)
    await journal.append(
        EventType.ACTION_PARSED,
        ActionParsedPayload(step=1, action=action),
    )
    await journal.append(
        EventType.POLICY_DECIDED,
        PolicyDecidedPayload(
            tool_call_id=CALL_ID,
            tool_name="run_tests",
            decision=PolicyDecision.ASK,
            reason_code="ASK",
        ),
    )
    await journal.append(
        EventType.APPROVAL_REQUESTED,
        ApprovalRequestedPayload(
            approval_request_id=REQUEST_ID,
            tool_call_id=CALL_ID,
            tool_name="run_tests",
            arguments_digest=arguments_digest(action.arguments),
            arguments_preview={
                "targets": ["tests/test_value.py"],
                "timeout_seconds": 120,
            },
            reason="verify fix",
        ),
    )
    running = transition_run(
        base,
        RunStatus.RUNNING,
        at=NOW,
        expected_version=base.version,
    )
    waiting = transition_run(
        running.model_copy(
            update={
                "last_event_sequence": journal.last_sequence,
                "budget_usage": running.budget_usage.model_copy(update={"steps_completed": 1}),
            }
        ),
        RunStatus.WAITING_APPROVAL,
        at=NOW,
        expected_version=running.version,
        pending_approval=ApprovalRequest(
            request_id=REQUEST_ID,
            tool_call_id=CALL_ID,
            tool_name="run_tests",
            arguments_digest=arguments_digest(action.arguments),
            arguments_preview={
                "targets": ["tests/test_value.py"],
                "timeout_seconds": 120,
            },
            reason="verify fix",
            requested_at=NOW,
        ),
    ).model_copy(update={"last_event_sequence": journal.last_sequence})
    run_store = ApprovalRunStore(waiting)
    factory = ApprovalExecutionFactory()
    leases = ApprovalLeaseStore()
    idempotency = ApprovalIdempotencyStore()
    active_control = ActiveRunControl()
    service = RunService(
        run_store=run_store,
        event_store=event_store,
        lease_store=leases,
        artifact_store=ApprovalArtifactStore(),
        idempotency_store=idempotency,
        execution_factory=factory,
        active_control=active_control,
        task_manager=RunTaskManager(
            active_control=active_control,
            shutdown_grace_seconds=1,
        ),
        clock=lambda: NOW,
        id_factory=incrementing_ids(),
    )
    return service, run_store, factory, leases, event_store, idempotency


@pytest.mark.parametrize(
    ("decision", "event_type"),
    (
        (ApprovalDecision.APPROVE, "APPROVAL_GRANTED"),
        (ApprovalDecision.DENY, "APPROVAL_DENIED"),
    ),
)
def test_approval_persists_decision_then_resumes_from_events(
    decision: ApprovalDecision,
    event_type: str,
) -> None:
    async def scenario() -> None:
        service, run_store, factory, leases, event_store, _ = await approval_fixture()

        accepted = await service.decide_approval(
            RUN_ID,
            approval_request_id=REQUEST_ID,
            decision=decision,
            expected_version=run_store.run.version,
            reason="operator decision",
            idempotency_key="approval-key-service-0001",
        )
        await service.shutdown()
        events = await event_store.list_events(RUN_ID)

        assert accepted.run.status is RunStatus.RUNNING
        assert any(event.type == event_type for event in events)
        assert factory.restored == 1
        assert factory.runtime.attached == 1
        assert factory.loop.states[0].pending_approval is not None
        assert factory.loop.states[0].pending_approval.decision is decision
        assert run_store.run.status is RunStatus.COMPLETED
        assert leases.released == [RUN_ID]

    asyncio.run(scenario())


def test_wrong_approval_request_is_rejected_without_execution() -> None:
    async def scenario() -> None:
        service, run_store, factory, leases, _, _ = await approval_fixture()

        with pytest.raises(ApprovalNotPending):
            await service.decide_approval(
                RUN_ID,
                approval_request_id=UUID(int=7_999),
                decision=ApprovalDecision.APPROVE,
                expected_version=run_store.run.version,
                reason="wrong request",
                idempotency_key="approval-key-wrong-0001",
            )

        assert factory.restored == 0
        assert leases.released == []
        assert run_store.run.status is RunStatus.WAITING_APPROVAL

    asyncio.run(scenario())


def test_same_approval_key_replays_without_second_restore() -> None:
    async def scenario() -> None:
        service, run_store, factory, _leases, _, _ = await approval_fixture()
        expected_version = run_store.run.version

        first = await service.decide_approval(
            RUN_ID,
            approval_request_id=REQUEST_ID,
            decision=ApprovalDecision.APPROVE,
            expected_version=expected_version,
            reason="operator approved",
            idempotency_key="approval-key-replay-0001",
        )
        replay = await service.decide_approval(
            RUN_ID,
            approval_request_id=REQUEST_ID,
            decision=ApprovalDecision.APPROVE,
            expected_version=expected_version,
            reason="operator approved",
            idempotency_key="approval-key-replay-0001",
        )
        await service.shutdown()

        assert replay.replayed is True
        assert replay.run.id == first.run.id
        assert factory.restored == 1
        assert run_store.run.status is RunStatus.COMPLETED

    asyncio.run(scenario())


def test_stale_approval_version_is_rejected_without_restore() -> None:
    async def scenario() -> None:
        service, run_store, factory, leases, _, _ = await approval_fixture()

        with pytest.raises(RunVersionConflict):
            await service.decide_approval(
                RUN_ID,
                approval_request_id=REQUEST_ID,
                decision=ApprovalDecision.APPROVE,
                expected_version=run_store.run.version - 1,
                reason="stale request",
                idempotency_key="approval-key-stale-0001",
            )

        assert factory.restored == 0
        assert leases.released == []
        assert run_store.run.status is RunStatus.WAITING_APPROVAL

    asyncio.run(scenario())
