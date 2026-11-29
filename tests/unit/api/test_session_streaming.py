import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import UUID

from codeturn.api.streaming import SessionEventStreamer
from codeturn.domain.enums import SessionStatus
from codeturn.domain.event import SessionEvent

NOW = datetime(2026, 11, 29, 12, tzinfo=UTC)
SESSION_ID = UUID(int=90_001)


class StreamingService:
    def __init__(self, *, archived: bool, event_on_first_read: bool = True) -> None:
        self.archived = archived
        self.event_on_first_read = event_on_first_read
        self.reads = 0

    async def list_events(self, session_id: UUID, *, after_sequence: int, limit: int):
        _ = session_id, limit
        self.reads += 1
        if self.event_on_first_read and after_sequence == 0:
            return (
                SessionEvent(
                    event_id=UUID(int=90_002),
                    session_id=SESSION_ID,
                    sequence=1,
                    type="SESSION_CREATED",
                    created_at=NOW,
                    payload={},
                ),
            )
        return ()

    async def get_session(self, session_id: UUID):
        _ = session_id
        return SimpleNamespace(
            status=SessionStatus.ARCHIVED if self.archived else SessionStatus.ACTIVE
        )


def test_session_stream_emits_persistent_event_and_heartbeat() -> None:
    async def scenario() -> None:
        streamer = SessionEventStreamer(
            StreamingService(archived=False),  # pyright: ignore[reportArgumentType]
            poll_interval_seconds=0.001,
            heartbeat_interval_seconds=0.001,
        )
        stream = streamer.stream(SESSION_ID, after_sequence=0)
        try:
            connected = await anext(stream)
            first = await anext(stream)
            heartbeat = await anext(stream)
        finally:
            await stream.aclose()

        assert connected == ": connected\n\n"
        assert "event: SESSION_CREATED" in first
        assert heartbeat == ": heartbeat\n\n"

    asyncio.run(scenario())


def test_archived_session_stream_closes_after_draining_events() -> None:
    async def scenario() -> None:
        streamer = SessionEventStreamer(
            StreamingService(archived=True, event_on_first_read=False),  # pyright: ignore[reportArgumentType]
            poll_interval_seconds=0.001,
        )
        frames = [
            frame
            async for frame in streamer.stream(SESSION_ID, after_sequence=0)
        ]
        assert frames == [": connected\n\n"]

    asyncio.run(scenario())
