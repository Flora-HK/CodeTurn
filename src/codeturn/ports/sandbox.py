from typing import Protocol, runtime_checkable
from uuid import UUID

from codeturn.domain.tooling import CommandResult
from codeturn.domain.workspace import WorkspaceRef


@runtime_checkable
class SandboxProvider(Protocol):
    async def execute(
        self,
        workspace: WorkspaceRef,
        *,
        session_id: UUID,
        turn_id: UUID,
        tool_call_id: UUID,
        command: tuple[str, ...],
        timeout_seconds: int,
        max_output_bytes: int,
    ) -> CommandResult: ...
