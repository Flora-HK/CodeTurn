from datetime import datetime
from typing import Protocol, runtime_checkable
from uuid import UUID

from codeturn.domain.event import SessionEvent
from codeturn.domain.memory import MemoryRecord, MemorySearchHit
from codeturn.domain.session import AgentSession


@runtime_checkable
class MemoryStore(Protocol):
    async def put(self, record: MemoryRecord) -> MemoryRecord: ...

    async def get(self, memory_id: UUID) -> MemoryRecord | None: ...

    async def search(
        self,
        query: str,
        *,
        namespace: str,
        limit: int = 10,
    ) -> tuple[MemorySearchHit, ...]: ...

    async def revoke(self, memory_id: UUID, *, at: datetime) -> MemoryRecord: ...

    async def put_with_event(
        self,
        record: MemoryRecord,
        *,
        session: AgentSession,
        event: SessionEvent,
    ) -> None: ...

    async def revoke_with_event(
        self,
        memory_id: UUID,
        *,
        at: datetime,
        session: AgentSession,
        event: SessionEvent,
    ) -> MemoryRecord: ...
