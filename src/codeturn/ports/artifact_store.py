from typing import Protocol, runtime_checkable
from uuid import UUID

from codeturn.domain.artifacts import ArtifactRef
from codeturn.domain.enums import ArtifactKind


@runtime_checkable
class ArtifactStore(Protocol):
    async def put(
        self,
        *,
        session_id: UUID,
        turn_id: UUID | None,
        kind: ArtifactKind,
        media_type: str,
        content: bytes,
    ) -> ArtifactRef: ...

    async def get(self, artifact: ArtifactRef) -> bytes: ...

    async def list(self, session_id: UUID) -> tuple[ArtifactRef, ...]: ...
