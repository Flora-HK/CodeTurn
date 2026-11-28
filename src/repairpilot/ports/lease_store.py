from datetime import datetime
from typing import Protocol, runtime_checkable
from uuid import UUID

from repairpilot.domain.lease import RunLease


@runtime_checkable
class LeaseStore(Protocol):
    async def acquire(
        self,
        run_id: UUID,
        owner_id: UUID,
        *,
        now: datetime,
        ttl_seconds: int,
    ) -> RunLease | None: ...

    async def renew(
        self,
        lease: RunLease,
        *,
        now: datetime,
        ttl_seconds: int,
    ) -> bool: ...

    async def release(self, lease: RunLease) -> None: ...
