import asyncio
from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID

import pytest

from repairpilot.domain.actions import FinishAction
from repairpilot.domain.enums import EventType
from repairpilot.domain.errors import EventSequenceConflict
from repairpilot.domain.events import ActionParsedPayload, EmptyPayload
from repairpilot.runtime.event_journal import EventJournal
from tests.component.runtime.fakes import InMemoryEventStore

FIXED_TIME = datetime(2026, 11, 27, 12, tzinfo=UTC)


def fixed_ids() -> Callable[[], UUID]:
    value = 0

    def next_id() -> UUID:
        nonlocal value
        value += 1
        return UUID(int=value)

    return next_id


def test_event_journal_assigns_consecutive_sequence() -> None:
    async def scenario() -> None:
        run_id = UUID("00000000-0000-4000-8000-000000000200")
        store = InMemoryEventStore()
        journal = EventJournal(
            run_id=run_id,
            event_store=store,
            clock=lambda: FIXED_TIME,
            id_factory=fixed_ids(),
        )
        await journal.append(
            EventType.ACTION_PARSED,
            ActionParsedPayload(step=0, action=FinishAction(summary="done")),
        )
        await journal.append(
            EventType.ACTION_PARSED,
            ActionParsedPayload(step=1, action=FinishAction(summary="done")),
        )
        events = await store.list_events(run_id)
        assert [event.sequence for event in events] == [1, 2]
        assert journal.last_sequence == 2

    asyncio.run(scenario())


def test_event_journal_propagates_sequence_conflict() -> None:
    async def scenario() -> None:
        run_id = UUID("00000000-0000-4000-8000-000000000200")
        store = InMemoryEventStore()
        first = EventJournal(
            run_id=run_id,
            event_store=store,
            clock=lambda: FIXED_TIME,
            id_factory=fixed_ids(),
        )
        second = EventJournal(
            run_id=run_id,
            event_store=store,
            clock=lambda: FIXED_TIME,
            id_factory=fixed_ids(),
        )
        await first.append(EventType.RUN_STARTED, EmptyPayload())
        with pytest.raises(EventSequenceConflict):
            await second.append(EventType.RUN_STARTED, EmptyPayload())

    asyncio.run(scenario())


def test_event_journal_continues_from_existing_sequence() -> None:
    async def scenario() -> None:
        run_id = UUID("00000000-0000-4000-8000-000000000200")
        store = InMemoryEventStore()
        seeded = EventJournal(
            run_id=run_id,
            event_store=store,
            clock=lambda: FIXED_TIME,
            id_factory=fixed_ids(),
        )
        await seeded.append(EventType.RUN_STARTED, EmptyPayload())

        resumed = EventJournal(
            run_id=run_id,
            event_store=store,
            clock=lambda: FIXED_TIME,
            id_factory=fixed_ids(),
            start_sequence=1,
        )
        await resumed.append(EventType.RUN_STARTED, EmptyPayload())
        events = await store.list_events(run_id)

        assert [event.sequence for event in events] == [1, 2]
        assert resumed.last_sequence == 2

    asyncio.run(scenario())
