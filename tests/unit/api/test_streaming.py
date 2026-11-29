import asyncio
from types import SimpleNamespace
from uuid import UUID

from repairpilot.api.streaming import PublicEventStreamer
from repairpilot.domain.enums import RunStatus
from repairpilot.domain.events import AgentEvent, EmptyPayload, RunStartedEvent

NOW = __import__("datetime").datetime(2026, 11, 28, 12, tzinfo=__import__("datetime").UTC)
RUN_ID = UUID(int=12_001)


class StreamingRunService:
    def __init__(
        self,
        *,
        status: RunStatus,
        event_on_second_query: bool = False,
    ) -> None:
        self.status = status
        self.event_on_second_query = event_on_second_query
        self.queries = 0

    async def list_events(
        self,
        run_id: UUID,
        *,
        after_sequence: int,
        limit: int,
    ) -> tuple[AgentEvent, ...]:
        _ = run_id, limit
        self.queries += 1
        if self.event_on_second_query and self.queries == 1:
            return ()
        if after_sequence < 2:
            return (
                RunStartedEvent(
                    event_id=UUID(int=12_002),
                    run_id=RUN_ID,
                    sequence=2,
                    created_at=NOW,
                    payload=EmptyPayload(),
                ),
            )
        return ()

    async def get(self, run_id: UUID) -> SimpleNamespace:
        _ = run_id
        return SimpleNamespace(status=self.status)


def test_stream_sends_heartbeat_while_run_is_active() -> None:
    async def scenario() -> None:
        service = StreamingRunService(status=RunStatus.RUNNING)
        streamer = PublicEventStreamer(
            service,  # pyright: ignore[reportArgumentType]
            poll_interval_seconds=0.001,
            heartbeat_interval_seconds=0.001,
        )
        stream = streamer.stream(RUN_ID, after_sequence=2)
        try:
            frame = await anext(stream)
        finally:
            await stream.aclose()

        assert frame == ": heartbeat\n\n"

    asyncio.run(scenario())


def test_terminal_stream_drains_events_added_during_final_status_read() -> None:
    async def scenario() -> None:
        service = StreamingRunService(
            status=RunStatus.COMPLETED,
            event_on_second_query=True,
        )
        streamer = PublicEventStreamer(
            service,  # pyright: ignore[reportArgumentType]
            poll_interval_seconds=0.001,
            heartbeat_interval_seconds=1,
        )

        frames = [frame async for frame in streamer.stream(RUN_ID, after_sequence=0)]

        assert len(frames) == 1
        assert "id: 2\n" in frames[0]

    asyncio.run(scenario())
