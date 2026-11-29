import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from repairpilot.adapters.database.run_store import PostgresRunStore
from repairpilot.domain.enums import RunStatus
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


def test_run_list_uses_stable_cursor_and_status_filter(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        from datetime import timedelta
        from uuid import UUID

        store = PostgresRunStore(session_factory)
        base = make_run()
        runs = tuple(
            base.model_copy(
                update={
                    "id": UUID(int=6_000 + index),
                    "updated_at": base.updated_at + timedelta(seconds=index),
                }
            )
            for index in range(1, 4)
        )
        for run in runs:
            await store.save(run, expected_version=None)

        first = await store.list_runs(status=None, limit=2, cursor=None)
        second = await store.list_runs(
            status=None,
            limit=2,
            cursor=first.next_cursor,
        )

        assert [item.id for item in first.items] == [runs[2].id, runs[1].id]
        assert first.next_cursor is not None
        assert [item.id for item in second.items] == [runs[0].id]
        assert second.next_cursor is None

        completed = await store.list_runs(
            status=RunStatus.COMPLETED,
            limit=10,
            cursor=None,
        )
        assert completed.items == ()

    import asyncio

    asyncio.run(scenario())
