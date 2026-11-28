from typing import Protocol, runtime_checkable
from uuid import UUID

from repairpilot.domain.artifacts import ArtifactRef
from repairpilot.domain.enums import ArtifactKind


@runtime_checkable
class ArtifactStore(Protocol):
    async def put(
        self,
        run_id: UUID,
        kind: ArtifactKind,
        media_type: str,
        content: bytes,
    ) -> ArtifactRef: ...

    async def get(self, artifact: ArtifactRef) -> bytes: ...

    async def list(self, run_id: UUID) -> tuple[ArtifactRef, ...]: ...
