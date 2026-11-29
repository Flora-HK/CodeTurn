from typing import Protocol, runtime_checkable
from uuid import UUID

from codeturn.domain.checkpoint import TurnCheckpoint


@runtime_checkable
class CheckpointStore(Protocol):
    async def save(self, checkpoint: TurnCheckpoint) -> None: ...

    async def latest(self, turn_id: UUID) -> TurnCheckpoint | None: ...
