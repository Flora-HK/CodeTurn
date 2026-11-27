from typing import Protocol, runtime_checkable
from uuid import UUID

from repairpilot.domain.tooling import CommandResult
from repairpilot.domain.workspace import WorkspaceRef


@runtime_checkable
class SandboxProvider(Protocol):
    async def execute(
        self,
        workspace: WorkspaceRef,
        run_id: UUID,
        command: tuple[str, ...],
        *,
        timeout_seconds: int,
        max_output_bytes: int,
    ) -> CommandResult: ...
