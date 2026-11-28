import asyncio
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol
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
