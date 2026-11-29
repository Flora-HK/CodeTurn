from datetime import datetime
from typing import Protocol, runtime_checkable
from uuid import UUID

from codeturn.domain.lease import TurnLease


@runtime_checkable
class LeaseStore(Protocol):
    async def acquire(
        self,
        turn_id: UUID,
        owner_id: UUID,
        *,
        now: datetime,
        ttl_seconds: int,
    ) -> TurnLease | None: ...

    async def renew(
        self,
        lease: TurnLease,
        *,
        now: datetime,
        ttl_seconds: int,
    ) -> bool: ...

    async def release(self, lease: TurnLease) -> None: ...
