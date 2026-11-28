from datetime import UTC, datetime
from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from repairpilot.adapters.database.event_store import PostgresEventStore
from repairpilot.adapters.database.run_store import PostgresRunStore
from repairpilot.domain.checkpoint import Checkpoint
from repairpilot.domain.enums import EventType
from repairpilot.domain.errors import CheckpointInvalid, EventSequenceConflict
from repairpilot.domain.events import EmptyPayload, RunCreatedPayload
from repairpilot.runtime.event_journal import EventJournal
from tests.support.factories import make_run

pytestmark = pytest.mark.integration
NOW = datetime(2026, 11, 28, 12, tzinfo=UTC)


def ids():
    value = 0

    def next_id() -> UUID:
        nonlocal value
        value += 1
        return UUID(int=1_500 + value)

    return next_id


def journal_for(store: PostgresEventStore, run_id: UUID) -> EventJournal:
    return EventJournal(
        run_id=run_id,
        event_store=store,
        clock=lambda: NOW,
        id_factory=ids(),
    )


async def persisted_run(
    session_factory: async_sessionmaker[AsyncSession],
):
    run = make_run()
    await PostgresRunStore(session_factory).save(run, expected_version=None)
    return run


def test_event_round_trip_preserves_typed_payload(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        run = await persisted_run(session_factory)
        store = PostgresEventStore(session_factory)
        journal = journal_for(store, run.id)
        event = await journal.append(
            EventType.RUN_CREATED,
            RunCreatedPayload(spec=run.spec, budget=run.budget),
        )

        loaded = await store.list_events(run.id)
        assert loaded == (event,)
        assert isinstance(loaded[0].payload, RunCreatedPayload)

    import asyncio

    asyncio.run(scenario())


def test_event_append_rejects_stale_expected_sequence(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        run = await persisted_run(session_factory)
        store = PostgresEventStore(session_factory)
        journal = journal_for(store, run.id)
        await journal.append(EventType.RUN_STARTED, EmptyPayload())

        event = (await store.list_events(run.id))[0].model_copy(
            update={"event_id": UUID(int=1_999), "sequence": 2}
        )
        with pytest.raises(EventSequenceConflict):
            await store.append(event, expected_last_sequence=0)

    import asyncio

    asyncio.run(scenario())


def test_event_append_rejects_duplicate_sequence(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        run = await persisted_run(session_factory)
        store = PostgresEventStore(session_factory)
        journal = journal_for(store, run.id)
        event = await journal.append(EventType.RUN_STARTED, EmptyPayload())
        duplicate = event.model_copy(
            update={"event_id": UUID(int=2_001), "payload": EmptyPayload()}
        )

        with pytest.raises(EventSequenceConflict):
            await store.append(duplicate, expected_last_sequence=1)

    import asyncio

    asyncio.run(scenario())


def test_checkpoint_save_requires_committed_event(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        run = await persisted_run(session_factory)
        store = PostgresEventStore(session_factory)
        checkpoint = Checkpoint(
            checkpoint_id=UUID(int=2_100),
            run_id=run.id,
            version=1,
            last_event_sequence=1,
            next_step=1,
            workspace_ref=run.workspace_ref,
            created_at=NOW,
        )

        with pytest.raises(CheckpointInvalid):
            await store.save_checkpoint(checkpoint)

    import asyncio

    asyncio.run(scenario())


def test_checkpoint_versions_are_monotonic(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        run = await persisted_run(session_factory)
        store = PostgresEventStore(session_factory)
        await journal_for(store, run.id).append(EventType.RUN_STARTED, EmptyPayload())
        first = Checkpoint(
            checkpoint_id=UUID(int=2_200),
            run_id=run.id,
            version=1,
            last_event_sequence=1,
            next_step=1,
            workspace_ref=run.workspace_ref,
            created_at=NOW,
        )
        await store.save_checkpoint(first)
        stale = first.model_copy(update={"checkpoint_id": UUID(int=2_201)})

        with pytest.raises(CheckpointInvalid):
            await store.save_checkpoint(stale)
        assert await store.latest_checkpoint(run.id) == first

    import asyncio

    asyncio.run(scenario())
