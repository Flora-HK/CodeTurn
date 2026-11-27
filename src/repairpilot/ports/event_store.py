from typing import Protocol, runtime_checkable
from uuid import UUID

from repairpilot.domain.checkpoint import Checkpoint
from repairpilot.domain.events import AgentEvent


@runtime_checkable
class EventStore(Protocol):
    async def append(
        self,
        event: AgentEvent,
        *,
        expected_last_sequence: int,
    ) -> None: ...

    async def list_events(
        self,
        run_id: UUID,
        *,
        after_sequence: int = 0,
        limit: int = 100,
    ) -> tuple[AgentEvent, ...]: ...

    async def latest_checkpoint(self, run_id: UUID) -> Checkpoint | None: ...

    async def save_checkpoint(self, checkpoint: Checkpoint) -> None: ...
