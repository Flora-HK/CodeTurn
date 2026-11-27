from uuid import UUID

from repairpilot.domain.checkpoint import Checkpoint
from repairpilot.domain.errors import EventSequenceConflict
from repairpilot.domain.events import AgentEvent


class InMemoryEventStore:
    def __init__(self) -> None:
        self._events: dict[UUID, list[AgentEvent]] = {}
        self._checkpoints: dict[UUID, Checkpoint] = {}

    async def append(
        self,
        event: AgentEvent,
        *,
        expected_last_sequence: int,
    ) -> None:
        events = self._events.setdefault(event.run_id, [])
        current = events[-1].sequence if events else 0
        if expected_last_sequence != current or event.sequence != current + 1:
            raise EventSequenceConflict("event sequence conflict")
        events.append(event)

    async def list_events(
        self,
        run_id: UUID,
        *,
        after_sequence: int = 0,
        limit: int = 100,
    ) -> tuple[AgentEvent, ...]:
        return tuple(
            event for event in self._events.get(run_id, ()) if event.sequence > after_sequence
        )[:limit]

    async def latest_checkpoint(self, run_id: UUID) -> Checkpoint | None:
        return self._checkpoints.get(run_id)

    async def save_checkpoint(self, checkpoint: Checkpoint) -> None:
        self._checkpoints[checkpoint.run_id] = checkpoint
