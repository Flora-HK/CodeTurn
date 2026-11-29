from typing import Protocol, runtime_checkable

from codeturn.domain.extensions import RepositorySearchEvidence
from codeturn.domain.workspace import WorkspaceRef


@runtime_checkable
class RepositorySearch(Protocol):
    async def search(
        self,
        workspace: WorkspaceRef,
        query: str,
        *,
        limit: int,
    ) -> RepositorySearchEvidence: ...
