from uuid import UUID

from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from codeturn.adapters.artifacts.local import LocalArtifactWriter
from codeturn.adapters.database.tables import agent_artifacts
from codeturn.domain.artifacts import ArtifactRef
from codeturn.domain.enums import ArtifactKind


class PostgresArtifactStore:
    def __init__(
        self,
        *,
        writer: LocalArtifactWriter,
        session_factory: async_sessionmaker[AsyncSession],
    ) -> None:
        self._writer = writer
        self._session_factory = session_factory

    async def put(
        self,
        *,
        session_id: UUID,
        turn_id: UUID | None,
        kind: ArtifactKind,
        media_type: str,
        content: bytes,
    ) -> ArtifactRef:
        reference = self._writer.write(
            session_id=session_id,
            turn_id=turn_id,
            kind=kind,
            media_type=media_type,
            content=content,
        )
        try:
            async with self._session_factory() as db, db.begin():
                await db.execute(
                    insert(agent_artifacts).values(
                        artifact_id=reference.artifact_id,
                        session_id=reference.session_id,
                        turn_id=reference.turn_id,
                        kind=reference.kind.value,
                        media_type=reference.media_type,
                        size_bytes=reference.size_bytes,
                        sha256=reference.sha256,
                        storage_ref=reference.storage_ref,
                        created_at=reference.created_at,
                    )
                )
        except Exception:
            self._writer.remove(reference)
            raise
        return reference

    async def get(self, artifact: ArtifactRef) -> bytes:
        return self._writer.read(artifact)

    async def list(self, session_id: UUID) -> tuple[ArtifactRef, ...]:
        async with self._session_factory() as db:
            rows = (
                (
                    await db.execute(
                        select(agent_artifacts)
                        .where(agent_artifacts.c.session_id == session_id)
                        .order_by(agent_artifacts.c.created_at)
                    )
                )
                .mappings()
                .all()
            )
        return tuple(
            ArtifactRef(
                artifact_id=row["artifact_id"],
                session_id=row["session_id"],
                turn_id=row["turn_id"],
                kind=ArtifactKind(row["kind"]),
                media_type=row["media_type"],
                size_bytes=row["size_bytes"],
                sha256=row["sha256"],
                storage_ref=row["storage_ref"],
                created_at=row["created_at"],
            )
            for row in rows
        )
