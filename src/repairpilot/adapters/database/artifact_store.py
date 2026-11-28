from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from repairpilot.adapters.artifacts.local import LocalArtifactWriter
from repairpilot.adapters.database.tables import (
    AGENT_ARTIFACTS_TABLE,
    AgentArtifactRow,
    AgentRunRow,
)
from repairpilot.domain.artifacts import ArtifactRef
from repairpilot.domain.enums import ArtifactKind


class PostgresArtifactStore:
    def __init__(
        self,
        artifacts: LocalArtifactWriter,
        session_factory: async_sessionmaker[AsyncSession],
    ) -> None:
        self._artifacts = artifacts
        self._session_factory = session_factory

    async def put(
        self,
        run_id: UUID,
        kind: ArtifactKind,
        media_type: str,
        content: bytes,
    ) -> ArtifactRef:
        async with self._session_factory() as session:
            run = await session.get(AgentRunRow, run_id)
            if run is None:
                raise ValueError("artifact run does not exist")
            workspace_id = UUID(str(run.workspace_ref["workspace_id"]))
            stored = self._artifacts.write(
                workspace_id,
                run_id,
                kind,
                media_type,
                content,
            )
            session.add(
                AgentArtifactRow(
                    artifact_id=stored.ref.artifact_id,
                    run_id=run_id,
                    kind=kind.value,
                    media_type=media_type,
                    size_bytes=stored.ref.size_bytes,
                    sha256=stored.ref.sha256,
                    storage_ref=stored.ref.storage_ref,
                    created_at=stored.ref.created_at,
                )
            )
            await session.commit()
        return stored.ref

    async def get(self, artifact: ArtifactRef) -> bytes:
        async with self._session_factory() as session:
            run = await session.get(AgentRunRow, artifact.run_id)
        if run is None:
            raise ValueError("artifact run does not exist")
        workspace_id = UUID(str(run.workspace_ref["workspace_id"]))
        return self._artifacts.read(workspace_id, artifact)

    async def list(self, run_id: UUID) -> tuple[ArtifactRef, ...]:
        async with self._session_factory() as session:
            rows = (
                await session.scalars(
                    select(AgentArtifactRow)
                    .where(AGENT_ARTIFACTS_TABLE.c.run_id == run_id)
                    .order_by(AGENT_ARTIFACTS_TABLE.c.created_at)
                )
            ).all()
        return tuple(self._to_ref(row) for row in rows)

    def _to_ref(self, row: AgentArtifactRow) -> ArtifactRef:
        return ArtifactRef(
            artifact_id=row.artifact_id,
            run_id=row.run_id,
            kind=ArtifactKind(row.kind),
            media_type=row.media_type,
            size_bytes=row.size_bytes,
            sha256=row.sha256,
            storage_ref=row.storage_ref,
            created_at=row.created_at,
        )
