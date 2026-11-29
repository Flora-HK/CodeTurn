import asyncio
import time
from collections.abc import AsyncGenerator
from uuid import UUID

from repairpilot.api.projections import event_response
from repairpilot.application.runs import RunService
from repairpilot.domain.events import AgentEvent
from repairpilot.domain.run import TERMINAL_STATUSES


class PublicEventStreamer:
    def __init__(
        self,
        run_service: RunService,
        *,
        poll_interval_seconds: float = 0.5,
        heartbeat_interval_seconds: float = 15.0,
    ) -> None:
        if poll_interval_seconds <= 0:
            raise ValueError("poll_interval_seconds must be positive")
        if heartbeat_interval_seconds <= 0:
            raise ValueError("heartbeat_interval_seconds must be positive")
        self._run_service = run_service
        self._poll_interval_seconds = poll_interval_seconds
        self._heartbeat_interval_seconds = heartbeat_interval_seconds

    async def stream(
        self,
        run_id: UUID,
        *,
        after_sequence: int,
    ) -> AsyncGenerator[str]:
        last_sequence = after_sequence
        last_heartbeat = time.monotonic()
        while True:
            events = await self._run_service.list_events(
                run_id,
                after_sequence=last_sequence,
                limit=100,
            )
            if events:
                for event in events:
                    yield _frame(event)
                    last_sequence = event.sequence
                continue

            run = await self._run_service.get(run_id)
            if run.status in TERMINAL_STATUSES:
                final_events = await self._run_service.list_events(
                    run_id,
                    after_sequence=last_sequence,
                    limit=100,
                )
                if final_events:
                    for event in final_events:
                        yield _frame(event)
                        last_sequence = event.sequence
                    continue
                return

            now = time.monotonic()
            if now - last_heartbeat >= self._heartbeat_interval_seconds:
                yield ": heartbeat\n\n"
                last_heartbeat = now
            await asyncio.sleep(self._poll_interval_seconds)


def _frame(event: AgentEvent) -> str:
    data = event_response(event).model_dump_json()
    return f"id: {event.sequence}\nevent: {event.type}\ndata: {data}\n\n"
