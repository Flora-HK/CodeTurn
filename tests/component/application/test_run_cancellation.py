import asyncio
from typing import Any
from uuid import UUID

from repairpilot.application.execution import RunExecution
from repairpilot.application.runs import CreateRunCommand
from repairpilot.domain.enums import AcceptanceKind, RunStatus
from repairpilot.domain.enums import TestStatus as RunTestStatus
from repairpilot.domain.run import AgentRun, RunOutcome, transition_run
from repairpilot.runtime.cancellation import CancellationSignal
from tests.component.application.test_run_service import (
    NOW,
    RUN_ID,
    service_for,
)
from tests.support.factories import make_run


class BlockingCancellationLoop:
    def __init__(self, cancellation: CancellationSignal) -> None:
        self.cancellation = cancellation
        self.started = asyncio.Event()
        self.calls = 0

    async def run(self, run: AgentRun) -> AgentRun:
        self.calls += 1
        running = transition_run(run, RunStatus.RUNNING, at=NOW, expected_version=run.version)
        self.started.set()
        while not self.cancellation.requested:
            await asyncio.sleep(0)
        return transition_run(
            running,
            RunStatus.CANCELLED,
            at=NOW,
            expected_version=running.version,
        )

    async def resume(
        self,
        run: AgentRun,
        state: Any,
        *,
        next_checkpoint_version: int | None = None,
    ) -> AgentRun:
        raise NotImplementedError(run, state, next_checkpoint_version)


class FakeRecoveryRunner:
    def __init__(self, result: AgentRun) -> None:
        self.result = result
        self.calls: list[tuple[UUID, UUID, int]] = []

    async def resume(
        self,
        run_id: UUID,
        owner_id: UUID,
        *,
        lease_ttl_seconds: int = 60,
    ) -> AgentRun:
        self.calls.append((run_id, owner_id, lease_ttl_seconds))
        return self.result


class FakeRecoveryFactory:
    def __init__(self, runner: FakeRecoveryRunner) -> None:
        self.runner = runner

    def __call__(self, execution: RunExecution) -> FakeRecoveryRunner:
        _ = execution
        return self.runner


def test_cancel_active_run_waits_for_safe_point() -> None:
    async def scenario() -> None:
        service, run_store, factory, _ = service_for()
        original_start = factory.start
        blocking_loop = BlockingCancellationLoop(CancellationSignal())

        async def start(
            command: CreateRunCommand,
            *,
            cancellation: CancellationSignal,
        ) -> RunExecution:
            blocking_loop.cancellation = cancellation
            execution = await original_start(command, cancellation=cancellation)
            return RunExecution(
                workspace_ref=execution.workspace_ref,
                workspace_runtime=execution.workspace_runtime,
                loop=blocking_loop,
            )

        factory.start = start  # type: ignore[method-assign]
        create_task = asyncio.create_task(
            service.create(
                factory_command(),
                idempotency_key="create-key-cancel",
            )
        )
        await blocking_loop.started.wait()
        current = await run_store.get(RUN_ID)
        assert current is not None

        cancelled = await service.cancel(
            RUN_ID,
            expected_version=current.version,
            reason="user_requested",
            idempotency_key="cancel-key-00001",
        )
        created = await create_task

        assert cancelled.run.status is RunStatus.CANCELLED
        assert created.run.id == cancelled.run.id
        assert created.run.status is RunStatus.CANCELLED
        assert blocking_loop.calls == 1

    asyncio.run(scenario())


def test_resume_uses_recovery_runner_and_cleans_terminal_workspace() -> None:
    async def scenario() -> None:
        running = transition_run(
            make_run().model_copy(update={"id": RUN_ID}),
            RunStatus.RUNNING,
            at=NOW,
            expected_version=1,
        )
        completed = transition_run(
            running,
            RunStatus.COMPLETED,
            at=NOW,
            expected_version=running.version,
            outcome=RunOutcome(
                summary="recovered",
                acceptance_kind=AcceptanceKind.NON_TEST,
                test_status=RunTestStatus.UNKNOWN,
            ),
        )
        recovery = FakeRecoveryRunner(completed)
        service, run_store, factory, _ = service_for(recovery_factory=FakeRecoveryFactory(recovery))
        await run_store.save(running, expected_version=None)

        async def restore(
            run: AgentRun,
            *,
            cancellation: CancellationSignal,
        ) -> RunExecution:
            _ = run, cancellation
            return RunExecution(
                workspace_ref=completed.workspace_ref,
                workspace_runtime=factory.runtime,
                loop=factory.loop,
            )

        factory.restore = restore  # type: ignore[method-assign]
        result = await service.resume(
            RUN_ID,
            expected_version=running.version,
            idempotency_key="resume-key-00001",
        )

        assert result.run.status is RunStatus.COMPLETED
        assert recovery.calls[0][0] == RUN_ID
        assert recovery.calls[0][2] == 60
        assert factory.runtime.destroyed

    asyncio.run(scenario())


def test_terminal_cancel_is_idempotent_and_started_by_idempotency_key() -> None:
    async def scenario() -> None:
        service, _, factory, _ = service_for()
        created = await service.create(
            factory_command(),
            idempotency_key="create-key-terminal",
        )

        first = await service.cancel(
            created.run.id,
            expected_version=created.run.version,
            reason="user_requested",
            idempotency_key="cancel-key-terminal",
        )
        replay = await service.cancel(
            created.run.id,
            expected_version=created.run.version,
            reason="user_requested",
            idempotency_key="cancel-key-terminal",
        )

        assert first.run.status is RunStatus.COMPLETED
        assert replay.replayed is True
        assert replay.run == first.run
        assert factory.loop.calls == 1

    asyncio.run(scenario())


def factory_command():
    from tests.component.application.test_run_service import command

    return command()
