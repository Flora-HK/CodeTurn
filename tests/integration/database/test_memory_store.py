import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from codeturn.adapters.database.memory_store import PostgresMemoryStore
from codeturn.adapters.database.tables import (
    agent_memories,
    agent_memory_revisions,
    agent_memory_sources,
)
from codeturn.domain.memory import (
    MemoryKind,
    MemoryRecord,
    MemorySensitivity,
    MemorySourceKind,
    MemoryStatus,
    MemoryVerification,
)

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 11, 16, tzinfo=UTC)


@pytest.fixture
def store(
    session_factory: async_sessionmaker[AsyncSession],
) -> PostgresMemoryStore:
    return PostgresMemoryStore(session_factory, clock=lambda: NOW)


@pytest.fixture(autouse=True)
def clean_memory_tables(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def clean() -> None:
        async with session_factory() as db, db.begin():
            await db.execute(delete(agent_memory_sources))
            await db.execute(delete(agent_memory_revisions))
            await db.execute(delete(agent_memories))

    asyncio.run(clean())


def memory(
    *,
    memory_id: UUID,
    namespace: str = "user/operator-a",
    content: str = "API must remain stable",
    sensitivity: MemorySensitivity = MemorySensitivity.PROJECT_PRIVATE,
    status: MemoryStatus = MemoryStatus.ADMITTED,
    valid_from: datetime = NOW - timedelta(hours=1),
    valid_to: datetime | None = None,
    source_kind: MemorySourceKind = MemorySourceKind.EXPLICIT_USER,
    source_event_ids: tuple[UUID, ...] = (UUID(int=80_001),),
    source_artifact_ids: tuple[UUID, ...] = (),
    source_hashes: tuple[str, ...] = ("a" * 64,),
    supersedes: tuple[UUID, ...] = (),
) -> MemoryRecord:
    return MemoryRecord(
        memory_id=memory_id,
        revision=1,
        namespace=namespace,
        kind=MemoryKind.PROJECT_FACT,
        content=content,
        content_hash="b" * 64,
        source_kind=source_kind,
        source_event_ids=source_event_ids,
        source_artifact_ids=source_artifact_ids,
        source_hashes=source_hashes,
        valid_from=valid_from,
        valid_to=valid_to,
        supersedes=supersedes,
        superseded_by=None,
        verification=MemoryVerification.OPERATOR_APPROVED,
        sensitivity=sensitivity,
        status=status,
        created_at=NOW,
        updated_at=NOW,
    )


def test_memory_store_round_trips_current_record(
    store: PostgresMemoryStore,
) -> None:
    superseded = UUID(int=80_200)
    record = memory(
        memory_id=UUID(int=80_100),
        source_kind=MemorySourceKind.VERIFIED_EVIDENCE,
        source_event_ids=(UUID(int=80_101), UUID(int=80_102)),
        source_artifact_ids=(UUID(int=80_103),),
        source_hashes=("c" * 64, "d" * 64, "e" * 64),
        supersedes=(superseded,),
    )

    async def scenario() -> MemoryRecord | None:
        await store.put(record)
        return await store.get(record.memory_id)

    restored = asyncio.run(scenario())

    assert restored == record


def test_search_filters_revoked_expired_future_sensitive_and_other_namespace(
    store: PostgresMemoryStore,
) -> None:
    admitted = memory(
        memory_id=UUID(int=81_001),
        content="API must remain stable",
    )
    revoked = memory(
        memory_id=UUID(int=81_002),
        content="API uses SQLite",
    )
    expired = memory(
        memory_id=UUID(int=81_003),
        content="API expires yesterday",
        valid_from=NOW - timedelta(days=2),
        valid_to=NOW - timedelta(days=1),
    )
    future = memory(
        memory_id=UUID(int=81_004),
        content="API is future only",
        valid_from=NOW + timedelta(days=1),
    )
    sensitive = memory(
        memory_id=UUID(int=81_005),
        content="API secret",
        sensitivity=MemorySensitivity.SENSITIVE,
    )
    other_namespace = memory(
        memory_id=UUID(int=81_006),
        namespace="user/operator-b",
        content="API can change",
    )

    async def scenario() -> tuple[str, ...]:
        for record in (
            admitted,
            revoked,
            expired,
            future,
            sensitive,
            other_namespace,
        ):
            await store.put(record)
        await store.revoke(revoked.memory_id, at=NOW)
        hits = await store.search(
            "API",
            namespace="user/operator-a",
            limit=10,
        )
        return tuple(hit.record.content for hit in hits)

    contents = asyncio.run(scenario())

    assert contents == ("API must remain stable",)


def test_revoke_hides_memory_from_search_and_preserves_revision(
    store: PostgresMemoryStore,
) -> None:
    record = memory(memory_id=UUID(int=82_001))

    async def scenario() -> tuple[MemoryRecord, tuple[str, ...], MemoryRecord | None]:
        await store.put(record)
        revoked = await store.revoke(record.memory_id, at=NOW + timedelta(minutes=5))
        hits = await store.search("API", namespace=record.namespace)
        stored = await store.get(record.memory_id)
        return revoked, tuple(hit.record.content for hit in hits), stored

    revoked, contents, stored = asyncio.run(scenario())

    assert revoked.status is MemoryStatus.REVOKED
    assert revoked.updated_at == NOW + timedelta(minutes=5)
    assert contents == ()
    assert stored == revoked


def test_blank_query_returns_no_hits(
    store: PostgresMemoryStore,
) -> None:
    async def scenario() -> tuple[str, ...]:
        hits = await store.search("   ", namespace="user/operator-a")
        return tuple(hit.record.content for hit in hits)

    assert asyncio.run(scenario()) == ()


def test_search_uses_injected_clock_for_validity(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    record = memory(
        memory_id=UUID(int=83_001),
        content="API becomes valid later",
        valid_from=NOW + timedelta(days=1),
    )

    async def scenario() -> tuple[tuple[str, ...], tuple[str, ...]]:
        current_store = PostgresMemoryStore(
            session_factory,
            clock=lambda: NOW,
        )
        await current_store.put(record)
        before = await current_store.search("API", namespace=record.namespace)

        later_store = PostgresMemoryStore(
            session_factory,
            clock=lambda: NOW + timedelta(days=2),
        )
        after = await later_store.search("API", namespace=record.namespace)
        return (
            tuple(hit.record.content for hit in before),
            tuple(hit.record.content for hit in after),
        )

    before_contents, after_contents = asyncio.run(scenario())

    assert before_contents == ()
    assert after_contents == ("API becomes valid later",)
