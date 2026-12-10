from uuid import UUID

from codeturn.domain.event import SessionEvent
from codeturn.ports.session_store import SessionRepository

DEFAULT_EVENT_BATCH_SIZE = 1_000


async def list_all_events(
    repository: SessionRepository,
    session_id: UUID,
    *,
    batch_size: int = DEFAULT_EVENT_BATCH_SIZE,
) -> tuple[SessionEvent, ...]:
    if batch_size <= 0 or batch_size > 1_000:
        raise ValueError("event batch size must be between 1 and 1000")
    events: list[SessionEvent] = []
    cursor = 0
    while True:
        batch = await repository.list_events(
            session_id,
            after_sequence=cursor,
            limit=batch_size,
        )
        if not batch:
            break
        if batch[0].sequence <= cursor:
            raise ValueError("event repository returned a non-advancing page")
        events.extend(batch)
        cursor = batch[-1].sequence
        if len(batch) < batch_size:
            break
    return tuple(events)
