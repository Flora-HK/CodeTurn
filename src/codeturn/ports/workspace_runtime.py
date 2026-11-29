from typing import Protocol, runtime_checkable

from codeturn.domain.workspace import WorkspaceRef, WorkspaceSpec


@runtime_checkable
class WorkspaceRuntime(Protocol):
    async def create(self, spec: WorkspaceSpec) -> WorkspaceRef: ...

    async def attach(self, workspace: WorkspaceRef) -> WorkspaceRef: ...

    async def destroy(self, workspace: WorkspaceRef) -> None: ...

    async def commit(self, workspace: WorkspaceRef) -> str: ...
