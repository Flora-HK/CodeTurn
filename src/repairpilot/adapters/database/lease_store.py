from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import or_, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from repairpilot.adapters.database.tables import AGENT_RUNS_TABLE
from repairpilot.domain.lease import RunLease


class PostgresLeaseStore:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
    ) -> None:
        self._session_factory = session_factory

    async def acquire(
        self,
        run_id: UUID,
        owner_id: UUID,
        *,
        now: datetime,
        ttl_seconds: int,
    ) -> RunLease | None:
        expires_at = now + timedelta(seconds=ttl_seconds)
        async with self._session_factory() as session:
            result = await session.execute(
                update(AGENT_RUNS_TABLE)
                .where(
                    AGENT_RUNS_TABLE.c.id == run_id,
                    or_(
                        AGENT_RUNS_TABLE.c.lease_owner.is_(None),
                        AGENT_RUNS_TABLE.c.lease_expires_at <= now,
                    ),
                )
                .values(
                    lease_owner=owner_id,
                    lease_expires_at=expires_at,
                )
                .returning(
                    AGENT_RUNS_TABLE.c.lease_owner,
                    AGENT_RUNS_TABLE.c.lease_expires_at,
                )
            )
            row = result.first()
            if row is None:
                await session.rollback()
                return None
            await session.commit()
        return RunLease(
            run_id=run_id,
            owner_id=row.lease_owner,
            expires_at=row.lease_expires_at,
        )

    async def renew(
        self,
        lease: RunLease,
        *,
        now: datetime,
        ttl_seconds: int,
    ) -> bool:
        expires_at = now + timedelta(seconds=ttl_seconds)
        async with self._session_factory() as session:
            result = await session.execute(
                update(AGENT_RUNS_TABLE)
                .where(
                    AGENT_RUNS_TABLE.c.id == lease.run_id,
                    AGENT_RUNS_TABLE.c.lease_owner == lease.owner_id,
                    AGENT_RUNS_TABLE.c.lease_expires_at > now,
                )
                .values(lease_expires_at=expires_at)
                .returning(AGENT_RUNS_TABLE.c.id)
            )
            renewed = result.first() is not None
            await session.commit() if renewed else await session.rollback()
        return renewed

    async def release(self, lease: RunLease) -> None:
        async with self._session_factory() as session:
            await session.execute(
                update(AGENT_RUNS_TABLE)
                .where(
                    AGENT_RUNS_TABLE.c.id == lease.run_id,
                    AGENT_RUNS_TABLE.c.lease_owner == lease.owner_id,
                )
                .values(lease_owner=None, lease_expires_at=None)
            )
            await session.commit()
