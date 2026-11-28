from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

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
