from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, insert, select, update
from sqlalchemy.engine import RowMapping
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from codeturn.adapters.database.tables import (
    agent_events,
    agent_memories,
    agent_memory_revisions,
    agent_memory_sources,
    agent_sessions,
)
from codeturn.domain.errors import VersionConflict
from codeturn.domain.event import SessionEvent
from codeturn.domain.memory import (
    MemoryKind,
    MemoryRecord,
    MemorySearchHit,
    MemorySensitivity,
    MemorySourceKind,
    MemoryStatus,
    MemoryVerification,
)
from codeturn.domain.session import AgentSession


class PostgresMemoryStore:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._clock = clock or (lambda: datetime.now(UTC))

    async def put(self, record: MemoryRecord) -> MemoryRecord:
        async with self._session_factory() as db, db.begin():
            await _insert_record(db, record)
        return record

    async def put_with_event(
        self,
        record: MemoryRecord,
        *,
        session: AgentSession,
        event: SessionEvent,
    ) -> None:
        async with self._session_factory() as db, db.begin():
            await _apply_session_event(db, session, event)
            await _insert_record(db, record)

    async def get(self, memory_id: UUID) -> MemoryRecord | None:
        async with self._session_factory() as db:
            row = (
                (
                    await db.execute(
                        select(agent_memories).where(
                            agent_memories.c.memory_id == memory_id
                        )
                    )
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                return None
            return await self._record_for_row(db, row)

    async def search(
        self,
        query: str,
        *,
        namespace: str,
        limit: int = 10,
    ) -> tuple[MemorySearchHit, ...]:
        normalized_query = query.strip()
        if not normalized_query:
            return ()
        if limit < 1:
            raise ValueError("memory search limit must be positive")
        now = self._clock()
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("memory search clock must return a timezone-aware datetime")
        now = now.astimezone(UTC)
        ts_query = func.websearch_to_tsquery("simple", normalized_query)
        document = func.to_tsvector("simple", agent_memories.c.content)
        score = func.ts_rank_cd(document, ts_query).label("score")
        statement = (
            select(agent_memories, score)
            .where(
                agent_memories.c.namespace == namespace,
                agent_memories.c.status == MemoryStatus.ADMITTED.value,
                agent_memories.c.valid_from <= now,
                (
                    agent_memories.c.valid_to.is_(None)
                    | (agent_memories.c.valid_to > now)
                ),
                agent_memories.c.sensitivity.in_(
                    (
                        MemorySensitivity.PUBLIC.value,
                        MemorySensitivity.PROJECT_PRIVATE.value,
                    )
                ),
                document.bool_op("@@")(ts_query),
            )
            .order_by(score.desc(), agent_memories.c.updated_at.desc())
            .limit(limit)
        )
        async with self._session_factory() as db:
            rows = (await db.execute(statement)).mappings().all()
            hits: list[MemorySearchHit] = []
            for row in rows:
                hits.append(
                    MemorySearchHit(
                        record=await self._record_for_row(db, row),
                        score=float(row["score"]),
                    )
                )
        return tuple(hits)

    async def revoke(self, memory_id: UUID, *, at: datetime) -> MemoryRecord:
        async with self._session_factory() as db, db.begin():
            row = await _revoke_row(db, memory_id, at=at)
            record = await self._record_for_row(db, row)
        return record

    async def revoke_with_event(
        self,
        memory_id: UUID,
        *,
        at: datetime,
        session: AgentSession,
        event: SessionEvent,
    ) -> MemoryRecord:
        async with self._session_factory() as db, db.begin():
            await _apply_session_event(db, session, event)
            row = await _revoke_row(db, memory_id, at=at)
            record = await self._record_for_row(db, row)
        return record

    async def _record_for_row(
        self,
        db: AsyncSession,
        row: RowMapping,
    ) -> MemoryRecord:
        revision = (
            (
                await db.execute(
                    select(agent_memory_revisions).where(
                        agent_memory_revisions.c.memory_id == row["memory_id"],
                        agent_memory_revisions.c.revision
                        == row["current_revision"],
                    )
                )
            )
            .mappings()
            .one()
        )
        source_rows = (
            (
                await db.execute(
                    select(agent_memory_sources)
                    .where(
                        agent_memory_sources.c.memory_id == row["memory_id"],
                        agent_memory_sources.c.revision
                        == row["current_revision"],
                    )
                    .order_by(agent_memory_sources.c.ordinal)
                )
            )
            .mappings()
            .all()
        )
        supersedes = tuple(
            UUID(value)
            for value in row["supersedes"]
        )
        return MemoryRecord(
            memory_id=row["memory_id"],
            revision=row["current_revision"],
            namespace=row["namespace"],
            kind=MemoryKind(row["kind"]),
            content=revision["content"],
            content_hash=revision["content_hash"],
            source_kind=MemorySourceKind(row["source_kind"]),
            source_event_ids=tuple(
                source["source_event_id"]
                for source in source_rows
                if source["source_event_id"] is not None
            ),
            source_artifact_ids=tuple(
                source["source_artifact_id"]
                for source in source_rows
                if source["source_artifact_id"] is not None
            ),
            source_hashes=tuple(
                source["source_hash"]
                for source in source_rows
            ),
            valid_from=row["valid_from"],
            valid_to=row["valid_to"],
            supersedes=supersedes,
            superseded_by=row["superseded_by"],
            verification=MemoryVerification(row["verification"]),
            sensitivity=MemorySensitivity(row["sensitivity"]),
            status=MemoryStatus(row["status"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )


def _source_rows(record: MemoryRecord) -> list[dict[str, object]]:
    references = [
        ("event", event_id)
        for event_id in record.source_event_ids
    ] + [
        ("artifact", artifact_id)
        for artifact_id in record.source_artifact_ids
    ]
    if len(record.source_hashes) != len(references):
        raise ValueError("source hashes must pair one-to-one with source references")
    return [
        {
            "memory_id": record.memory_id,
            "revision": record.revision,
            "ordinal": ordinal,
            "source_event_id": (
                reference_id
                if reference_kind == "event"
                else None
            ),
            "source_artifact_id": (
                reference_id
                if reference_kind == "artifact"
                else None
            ),
            "source_hash": source_hash,
        }
        for ordinal, ((reference_kind, reference_id), source_hash) in enumerate(
            zip(references, record.source_hashes, strict=True)
        )
    ]


async def _insert_record(db: AsyncSession, record: MemoryRecord) -> None:
    source_rows = _source_rows(record)
    await db.execute(
        insert(agent_memories).values(
            memory_id=record.memory_id,
            namespace=record.namespace,
            kind=record.kind.value,
            content=record.content,
            content_hash=record.content_hash,
            source_kind=record.source_kind.value,
            verification=record.verification.value,
            sensitivity=record.sensitivity.value,
            status=record.status.value,
            valid_from=record.valid_from,
            valid_to=record.valid_to,
            supersedes=[str(memory_id) for memory_id in record.supersedes],
            superseded_by=record.superseded_by,
            current_revision=record.revision,
            created_at=record.created_at,
            updated_at=record.updated_at,
        )
    )
    await db.execute(
        insert(agent_memory_revisions).values(
            memory_id=record.memory_id,
            revision=record.revision,
            content=record.content,
            content_hash=record.content_hash,
            created_at=record.created_at,
        )
    )
    await db.execute(insert(agent_memory_sources), source_rows)


async def _apply_session_event(
    db: AsyncSession,
    session: AgentSession,
    event: SessionEvent,
) -> None:
    result = await db.execute(
        update(agent_sessions)
        .where(
            agent_sessions.c.id == session.id,
            agent_sessions.c.last_event_sequence == event.sequence - 1,
            agent_sessions.c.version == session.version - 1,
        )
        .values(
            last_event_sequence=session.last_event_sequence,
            version=session.version,
            updated_at=session.updated_at,
        )
        .returning(agent_sessions.c.id)
    )
    if result.first() is None:
        raise VersionConflict("session event sequence conflict")
    await db.execute(
        insert(agent_events).values(
            event_id=event.event_id,
            session_id=event.session_id,
            turn_id=event.turn_id,
            step_id=event.step_id,
            sequence=event.sequence,
            type=event.type.value,
            schema_version=event.schema_version,
            created_at=event.created_at,
            payload=event.payload,
            causation_id=event.causation_id,
            correlation_id=event.correlation_id,
        )
    )


async def _revoke_row(
    db: AsyncSession,
    memory_id: UUID,
    *,
    at: datetime,
) -> RowMapping:
    row = (
        (
            await db.execute(
                update(agent_memories)
                .where(agent_memories.c.memory_id == memory_id)
                .values(
                    status=MemoryStatus.REVOKED.value,
                    updated_at=at,
                )
                .returning(agent_memories)
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise KeyError(f"memory not found: {memory_id}")
    return row
