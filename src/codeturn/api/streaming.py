import asyncio
import time
from collections.abc import AsyncGenerator
from uuid import UUID

from codeturn.api.projections import event_response
from codeturn.application.session_service import SessionService
from codeturn.domain.enums import SessionStatus
from codeturn.domain.event import SessionEvent


class SessionEventStreamer:
    def __init__(
        self,
        service: SessionService,
        *,
        poll_interval_seconds: float = 0.25,
        heartbeat_interval_seconds: float = 15.0,
    ) -> None:
        self._service = service
        self._poll = poll_interval_seconds
        self._heartbeat = heartbeat_interval_seconds

    async def stream(
        self,
        session_id: UUID,
        *,
        after_sequence: int,
        stop_when_archived: bool = True,
    ) -> AsyncGenerator[str]:
        last_sequence = after_sequence
        last_heartbeat = time.monotonic()
        yield ": connected\n\n"
        while True:
            events = await self._service.list_events(
                session_id,
                after_sequence=last_sequence,
                limit=500,
            )
            if events:
                for event in events:
                    yield _frame(event)
                    last_sequence = event.sequence
                continue
            session = await self._service.get_session(session_id)
            if stop_when_archived and session.status is SessionStatus.ARCHIVED:
                return
            now = time.monotonic()
            if now - last_heartbeat >= self._heartbeat:
                yield ": heartbeat\n\n"
                last_heartbeat = now
            await asyncio.sleep(self._poll)


def _frame(event: SessionEvent) -> str:
    data = event_response(event).model_dump_json()
    return f"id: {event.sequence}\nevent: {event.type.value}\ndata: {data}\n\n"
