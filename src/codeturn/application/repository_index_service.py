from uuid import UUID

from codeturn.domain.enums import ArtifactKind
from codeturn.domain.extensions import RepositoryMap
from codeturn.ports.artifact_store import ArtifactStore


class RepositoryMapPublisher:
    def __init__(self, artifacts: ArtifactStore) -> None:
        self._artifacts = artifacts

    async def publish(
        self,
        *,
        session_id: UUID,
        turn_id: UUID | None,
        repository_map: RepositoryMap,
    ):
        content = repository_map.model_dump_json(
            exclude_none=True,
            indent=None,
        ).encode("utf-8")
        return await self._artifacts.put(
            session_id=session_id,
            turn_id=turn_id,
            kind=ArtifactKind.REPOSITORY_MAP,
            media_type="application/vnd.codeturn.repository-map+json",
            content=content,
        )
