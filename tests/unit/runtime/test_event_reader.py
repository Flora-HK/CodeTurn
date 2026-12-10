import asyncio
from datetime import UTC, datetime
from uuid import UUID

import pytest

from codeturn.domain.enums import EventType
from codeturn.domain.event import SessionEvent
from codeturn.runtime.event_reader import list_all_events

NOW = datetime(2026, 12, 10, 12, tzinfo=UTC)
SESSION_ID = UUID(int=80_001)


class PagedRepository:
    def __init__(self, events: tuple[SessionEvent, ...]) -> None:
        self.events = events
        self.limits: list[int] = []
        self.cursors: list[int] = []

    async def list_events(
        self,
        session_id: UUID,
        *,
        after_sequence: int = 0,
        limit: int = 500,
    ) -> tuple[SessionEvent, ...]:
        assert session_id == SESSION_ID
        self.cursors.append(after_sequence)
        self.limits.append(limit)
        return tuple(
            event
            for event in self.events
            if event.sequence > after_sequence
        )[:limit]


def events(total: int) -> tuple[SessionEvent, ...]:
    return tuple(
        SessionEvent(
            event_id=UUID(int=90_000 + sequence),
            session_id=SESSION_ID,
            sequence=sequence,
            type=EventType.MODEL_REQUESTED,
            created_at=NOW,
            payload={},
        )
        for sequence in range(1, total + 1)
    )


@pytest.mark.parametrize("total", [501, 1_000, 5_000])
def test_event_reader_pages_past_default_repository_limit(total: int) -> None:
    repository = PagedRepository(events(total))

    result = asyncio.run(
        list_all_events(
            repository,  # pyright: ignore[reportArgumentType]
            SESSION_ID,
            batch_size=500,
        )
    )

    assert len(result) == total
    assert result[0].sequence == 1
    assert result[-1].sequence == total
    assert [event.sequence for event in result] == list(range(1, total + 1))
    assert all(limit <= 500 for limit in repository.limits)
    assert repository.cursors == list(range(0, total + 1, 500))
