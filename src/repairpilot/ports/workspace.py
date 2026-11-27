from typing import Protocol, runtime_checkable

from repairpilot.domain.workspace import WorkspaceRef, WorkspaceSpec


@runtime_checkable
class WorkspaceProvider(Protocol):
    async def create(self, spec: WorkspaceSpec) -> WorkspaceRef: ...

    async def destroy(self, workspace: WorkspaceRef) -> None: ...
