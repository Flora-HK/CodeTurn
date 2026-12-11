from datetime import datetime
from typing import Protocol, runtime_checkable
from uuid import UUID

from codeturn.domain.memory import MemoryRecord, MemorySearchHit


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
