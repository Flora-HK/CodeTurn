import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID

from codeturn.adapters.model.mock import ScriptedModelProvider
from codeturn.application.event_projection import InMemorySessionRepository
from codeturn.application.session_service import SessionService
from codeturn.domain.base import DomainModel
from codeturn.domain.checkpoint import TurnCheckpoint
from codeturn.domain.enums import TurnStatus, WorkspaceState
from codeturn.domain.lease import TurnLease
from codeturn.domain.model import ModelRequest, ModelResponse
from codeturn.domain.tooling import ToolExecutionScope
from codeturn.domain.workspace import WorkspaceRef
from codeturn.runtime.tools.registry import ToolRuntime

NOW = datetime(2026, 12, 5, 10, tzinfo=UTC)


class Clock:
    def __init__(self) -> None:
        self.value = NOW

    def __call__(self) -> datetime:
        self.value += timedelta(microseconds=1)
        return self.value


def ids(start: int):
    value = start

    def next_id() -> UUID:
        nonlocal value
        value += 1
        return UUID(int=value)

    return next_id


class MemoryCheckpointStore:
    def __init__(self) -> None:
        self.items: dict[UUID, list[TurnCheckpoint]] = {}

    async def save(self, checkpoint: TurnCheckpoint) -> None:
        self.items.setdefault(checkpoint.turn_id, []).append(checkpoint)

    async def latest(self, turn_id: UUID) -> TurnCheckpoint | None:
        values = self.items.get(turn_id, [])
        return values[-1] if values else None


class FakeWorkspaceRuntime:
    def __init__(self) -> None:
        self.ref = WorkspaceRef(
            workspace_id=UUID(int=9000),
            state=WorkspaceState.READY,
            base_commit="a" * 40,
            created_at=NOW,
        )

    async def create(self, spec):
        _ = spec
        return self.ref

    async def attach(self, workspace):
        return workspace

    async def destroy(self, workspace):
        _ = workspace

    async def commit(self, workspace):
        _ = workspace
        return "b" * 40


class NeverProvider:
    name = "never"
    model = "never"

    async def decide(self, request: ModelRequest) -> ModelResponse:
        _ = request
        raise AssertionError("model must not be called during uncertain recovery")


class BlockingProvider:
    name = "blocking"
    model = "blocking"

    def __init__(self) -> None:
        self.started = asyncio.Event()

    async def decide(self, request: ModelRequest) -> ModelResponse:
        _ = request
        self.started.set()
        await asyncio.Event().wait()
        raise AssertionError("unreachable")


class RecoveryProvider:
    name = "recovery"
    model = "recovery"

    def __init__(self) -> None:
        self.calls = 0

    async def decide(self, request: ModelRequest) -> ModelResponse:
        _ = request
        self.calls += 1
        return ModelResponse(
            content=(
                '{"type":"RESPOND","schema_version":"codeturn-v1",'
                '"content":"recovered"}'
            ),
            input_tokens=1,
            output_tokens=1,
        )


class MemoryLeaseStore:
    def __init__(self) -> None:
        self.owners: dict[UUID, TurnLease] = {}

    async def acquire(
        self,
        turn_id: UUID,
        owner_id: UUID,
        *,
        now: datetime,
        ttl_seconds: int,
    ) -> TurnLease | None:
        existing = self.owners.get(turn_id)
        if existing is not None and existing.expires_at > now:
            return None
        lease = TurnLease(
            turn_id=turn_id,
            owner_id=owner_id,
            expires_at=now + timedelta(seconds=ttl_seconds),
        )
        self.owners[turn_id] = lease
        return lease

    async def renew(
        self,
        lease: TurnLease,
        *,
        now: datetime,
        ttl_seconds: int,
    ) -> bool:
        _ = now, ttl_seconds
        return self.owners.get(lease.turn_id) == lease

    async def release(self, lease: TurnLease) -> None:
        if self.owners.get(lease.turn_id) == lease:
            self.owners.pop(lease.turn_id, None)


def test_tool_started_without_terminal_result_is_not_replayed() -> None:
    async def scenario() -> None:
        repository = InMemorySessionRepository()
        checkpoints = MemoryCheckpointStore()
        workspace = FakeWorkspaceRuntime()
        clock = Clock()
        tool_started = asyncio.Event()
        calls = 0

        async def blocking_handler(arguments: DomainModel, scope: ToolExecutionScope):
            nonlocal calls
            _ = arguments, scope
            calls += 1
            tool_started.set()
            await asyncio.Event().wait()
            raise AssertionError("unreachable")

        first = SessionService(
            repository=repository,
            provider=ScriptedModelProvider(
                (
                    ModelResponse(
                        content=(
                            '{"type":"CALL_TOOL","schema_version":"codeturn-v1",'
                            '"tool_name":"read_file","arguments":{"path":"example.py"},'
                            '"reason":"inspect"}'
                        ),
                        input_tokens=1,
                        output_tokens=1,
                    ),
                )
            ),
            clock=clock,
            id_factory=ids(100),
            workspace_runtime=workspace,
            tool_runtime=ToolRuntime(handlers={"read_file": blocking_handler}),
            checkpoint_store=checkpoints,
            run_scheduled_turns=True,
        )
        session = await first.create_session(
            mode="PROJECT",
            title="Tool uncertainty",
            repository_ref="local:demo",
            test_command=("python", "-m", "pytest", "-q"),
            idempotency_key="create-tool-uncertainty-0001",
        )
        sent = await first.send_message(
            session.id,
            content="inspect",
            expected_session_version=session.version,
            idempotency_key="send-tool-uncertainty-0001",
        )
        await asyncio.wait_for(tool_started.wait(), timeout=2)
        await first.shutdown()

        running = await repository.get_turn(sent.turn.id)
        assert running is not None and running.status is TurnStatus.RUNNING
        assert calls == 1

        second = SessionService(
            repository=repository,
            provider=NeverProvider(),
            clock=clock,
            id_factory=ids(300),
            workspace_runtime=workspace,
            tool_runtime=ToolRuntime(handlers={"read_file": blocking_handler}),
            checkpoint_store=checkpoints,
            run_scheduled_turns=True,
        )
        await second.recover()
        await second.wait_for_idle()

        failed = await repository.get_turn(sent.turn.id)
        events = await repository.list_events(session.id)
        assert failed is not None
        assert failed.status is TurnStatus.FAILED
        assert failed.failure_code == "TOOL_RESULT_UNCERTAIN"
        assert calls == 1
        assert not any(event.type.value == "TURN_RESUMED" for event in events)

    asyncio.run(scenario())


def test_two_recovery_workers_only_one_continues() -> None:
    async def scenario() -> None:
        repository = InMemorySessionRepository()
        checkpoints = MemoryCheckpointStore()
        leases = MemoryLeaseStore()
        clock = Clock()
        blocking = BlockingProvider()
        first = SessionService(
            repository=repository,
            provider=blocking,
            clock=clock,
            id_factory=ids(400),
            checkpoint_store=checkpoints,
            lease_store=leases,
            run_scheduled_turns=True,
        )
        session = await first.create_session(
            mode="CHAT",
            title="Recovery race",
            idempotency_key="create-recovery-race-0001",
        )
        sent = await first.send_message(
            session.id,
            content="recover once",
            expected_session_version=session.version,
            idempotency_key="send-recovery-race-0001",
        )
        await asyncio.wait_for(blocking.started.wait(), timeout=2)
        await first.shutdown()

        provider = RecoveryProvider()
        second = SessionService(
            repository=repository,
            provider=provider,
            clock=clock,
            id_factory=ids(500),
            checkpoint_store=checkpoints,
            lease_store=leases,
            run_scheduled_turns=True,
        )
        third = SessionService(
            repository=repository,
            provider=provider,
            clock=clock,
            id_factory=ids(700),
            checkpoint_store=checkpoints,
            lease_store=leases,
            run_scheduled_turns=True,
        )

        await asyncio.gather(second.recover(), third.recover())
        await asyncio.gather(second.wait_for_idle(), third.wait_for_idle())

        turn = await repository.get_turn(sent.turn.id)
        events = await repository.list_events(session.id)
        assert turn is not None
        assert turn.status is TurnStatus.COMPLETED
        assert provider.calls == 1
        assert sum(event.type.value == "TURN_RESUMED" for event in events) == 1
        assert sum(event.type.value == "ASSISTANT_MESSAGE_RECORDED" for event in events) == 1

    asyncio.run(scenario())
