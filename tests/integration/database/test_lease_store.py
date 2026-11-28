from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from repairpilot.adapters.database.lease_store import PostgresLeaseStore
from repairpilot.adapters.database.run_store import PostgresRunStore
from tests.support.factories import make_run

pytestmark = pytest.mark.integration
NOW = datetime(2026, 11, 28, 12, tzinfo=UTC)


def test_lease_acquire_is_atomic_for_one_owner(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        run = make_run()
        await PostgresRunStore(session_factory).save(run, expected_version=None)
        store = PostgresLeaseStore(session_factory)
        first = await store.acquire(run.id, UUID(int=3_001), now=NOW, ttl_seconds=60)
        second = await store.acquire(run.id, UUID(int=3_002), now=NOW, ttl_seconds=60)

        assert first is not None
        assert first.owner_id == UUID(int=3_001)
        assert second is None

    import asyncio

    asyncio.run(scenario())


def test_expired_lease_can_be_taken_but_live_lease_cannot(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        run = make_run()
        await PostgresRunStore(session_factory).save(run, expected_version=None)
        store = PostgresLeaseStore(session_factory)
        first = await store.acquire(run.id, UUID(int=3_101), now=NOW, ttl_seconds=1)
        assert first is not None
        live = await store.acquire(
            run.id,
            UUID(int=3_102),
            now=NOW + timedelta(microseconds=1_000),
            ttl_seconds=60,
        )
        expired = await store.acquire(
            run.id,
            UUID(int=3_103),
            now=NOW + timedelta(seconds=2),
            ttl_seconds=60,
        )

        assert live is None
        assert expired is not None
        assert expired.owner_id == UUID(int=3_103)

    import asyncio

    asyncio.run(scenario())


def test_lease_renew_requires_owner(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        run = make_run()
        await PostgresRunStore(session_factory).save(run, expected_version=None)
        store = PostgresLeaseStore(session_factory)
        lease = await store.acquire(run.id, UUID(int=3_201), now=NOW, ttl_seconds=60)
        assert lease is not None

        assert await store.renew(
            lease,
            now=NOW + timedelta(seconds=1),
            ttl_seconds=60,
        )
        wrong_owner = lease.model_copy(update={"owner_id": UUID(int=3_202)})
        assert not await store.renew(
            wrong_owner,
            now=NOW + timedelta(seconds=2),
            ttl_seconds=60,
        )
        await store.release(lease)
        assert not await store.renew(
            lease,
            now=NOW + timedelta(seconds=3),
            ttl_seconds=60,
        )

    import asyncio

    asyncio.run(scenario())
