import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from repairpilot.adapters.database.run_store import PostgresRunStore
from repairpilot.domain.errors import RunVersionConflict
from tests.support.factories import make_run

pytestmark = pytest.mark.integration


def test_run_round_trip_preserves_all_projection_fields(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        store = PostgresRunStore(session_factory)
        run = make_run()
        await store.save(run, expected_version=None)

        loaded = await store.get(run.id)
        assert loaded == run

    import asyncio

    asyncio.run(scenario())


def test_run_update_uses_optimistic_version(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        store = PostgresRunStore(session_factory)
        run = make_run()
        await store.save(run, expected_version=None)
        updated = run.model_copy(update={"version": run.version + 1})
        await store.save(updated, expected_version=run.version)

        with pytest.raises(RunVersionConflict):
            await store.save(run, expected_version=run.version)

    import asyncio

    asyncio.run(scenario())


def test_create_conflicts_on_existing_run_id(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        store = PostgresRunStore(session_factory)
        run = make_run()
        await store.save(run, expected_version=None)
        with pytest.raises(RunVersionConflict):
            await store.save(run, expected_version=None)

    import asyncio

    asyncio.run(scenario())
