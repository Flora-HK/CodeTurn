import asyncio
from collections.abc import Coroutine
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol
from uuid import UUID

from repairpilot.domain.run import AgentRun
from repairpilot.domain.workspace import WorkspaceRef
from repairpilot.ports.workspace_runtime import WorkspaceRuntime
from repairpilot.runtime.cancellation import CancellationSignal
from repairpilot.runtime.loop_state import LoopState

if TYPE_CHECKING:
    from repairpilot.application.runs import CreateRunCommand


class RunnableLoop(Protocol):
    async def run(self, run: AgentRun) -> AgentRun: ...

    async def resume(
        self,
        run: AgentRun,
        state: LoopState,
        *,
        next_checkpoint_version: int | None = None,
    ) -> AgentRun: ...


class ApprovalResumableLoop(Protocol):
    async def resume_after_approval(
        self,
        run: AgentRun,
        state: LoopState,
        *,
        next_checkpoint_version: int | None = None,
    ) -> AgentRun: ...


@dataclass(frozen=True, slots=True)
class RunExecution:
    workspace_ref: WorkspaceRef
    workspace_runtime: WorkspaceRuntime
    loop: RunnableLoop


class RunExecutionFactory(Protocol):
    async def start(
        self,
        command: CreateRunCommand,
        *,
        cancellation: CancellationSignal,
    ) -> RunExecution: ...

    async def restore(
        self,
        run: AgentRun,
        *,
        cancellation: CancellationSignal,
    ) -> RunExecution: ...


class RecoveryRunner(Protocol):
    async def resume(
        self,
        run_id: UUID,
        owner_id: UUID,
        *,
        lease_ttl_seconds: int = 60,
    ) -> AgentRun: ...


class RecoveryFactory(Protocol):
    def __call__(self, execution: RunExecution) -> RecoveryRunner: ...


@dataclass(slots=True)
class ActiveExecution:
    cancellation: CancellationSignal
    done: asyncio.Event
    result: AgentRun | None = None
    error: BaseException | None = None

    def complete(self, result: AgentRun) -> None:
        self.result = result
        self.done.set()

    def fail(self, error: BaseException) -> None:
        self.error = error
        self.done.set()


class ActiveRunControl:
    def __init__(self) -> None:
        self._active: dict[UUID, ActiveExecution] = {}

    def register(self, run_id: UUID, cancellation: CancellationSignal) -> ActiveExecution:
        active = ActiveExecution(cancellation=cancellation, done=asyncio.Event())
        self._active[run_id] = active
        return active

    def request_cancel(self, run_id: UUID, reason: str) -> ActiveExecution | None:
        active = self._active.get(run_id)
        if active is None:
            return None
        active.cancellation.request(reason)
        return active

    def unregister(self, run_id: UUID) -> None:
        self._active.pop(run_id, None)


class RunTaskManager:
    def __init__(
        self,
        *,
        active_control: ActiveRunControl,
        shutdown_grace_seconds: float = 5.0,
    ) -> None:
        if shutdown_grace_seconds < 0:
            raise ValueError("shutdown_grace_seconds cannot be negative")
        self._active_control = active_control
        self._shutdown_grace_seconds = shutdown_grace_seconds
        self._tasks: dict[UUID, asyncio.Task[Any]] = {}
        self._closing = False

    @property
    def active_count(self) -> int:
        return len(self._tasks)

    def spawn(
        self,
        run_id: UUID,
        operation: Coroutine[Any, Any, None],
    ) -> None:
        if self._closing:
            operation.close()
            raise RuntimeError("run task manager is shutting down")
        task = asyncio.create_task(operation, name=f"repairpilot-run-{run_id}")
        self._tasks[run_id] = task
        task.add_done_callback(lambda completed: self._task_done(run_id, completed))

    async def shutdown(self) -> None:
        self._closing = True
        tasks = tuple(self._tasks.items())
        for run_id, _ in tasks:
            self._active_control.request_cancel(run_id, "server_shutdown")
        if not tasks:
            return

        _, pending = await asyncio.wait(
            (task for _, task in tasks),
            timeout=self._shutdown_grace_seconds,
        )
        for task in pending:
            task.cancel()
        await asyncio.gather(*(task for _, task in tasks), return_exceptions=True)

    def _task_done(self, run_id: UUID, task: asyncio.Task[Any]) -> None:
        if self._tasks.get(run_id) is task:
            self._tasks.pop(run_id, None)
        if not task.cancelled():
            task.exception()
