from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import or_, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from codeturn.adapters.database.tables import agent_turns
from codeturn.domain.lease import TurnLease


class PostgresLeaseStore:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def acquire(
        self,
        turn_id: UUID,
        owner_id: UUID,
        *,
        now: datetime,
        ttl_seconds: int,
    ) -> TurnLease | None:
        expires_at = now + timedelta(seconds=ttl_seconds)
        async with self._session_factory() as db, db.begin():
            result = await db.execute(
                update(agent_turns)
                .where(
                    agent_turns.c.id == turn_id,
                    agent_turns.c.status.in_(
                        ["QUEUED", "RUNNING", "WAITING_APPROVAL"]
                    ),
                    or_(
                        agent_turns.c.lease_owner.is_(None),
                        agent_turns.c.lease_expires_at <= now,
                    ),
                )
                .values(lease_owner=owner_id, lease_expires_at=expires_at)
                .returning(agent_turns.c.lease_owner, agent_turns.c.lease_expires_at)
            )
            row = result.first()
            if row is None:
                return None
        return TurnLease(
            turn_id=turn_id,
            owner_id=row.lease_owner,
            expires_at=row.lease_expires_at,
        )

    async def renew(
        self,
        lease: TurnLease,
        *,
        now: datetime,
        ttl_seconds: int,
    ) -> bool:
        expires_at = now + timedelta(seconds=ttl_seconds)
        async with self._session_factory() as db, db.begin():
            result = await db.execute(
                update(agent_turns)
                .where(
                    agent_turns.c.id == lease.turn_id,
                    agent_turns.c.lease_owner == lease.owner_id,
                    agent_turns.c.lease_expires_at > now,
                )
                .values(lease_expires_at=expires_at)
                .returning(agent_turns.c.id)
            )
            return result.first() is not None

    async def release(self, lease: TurnLease) -> None:
        async with self._session_factory() as db, db.begin():
            await db.execute(
                update(agent_turns)
                .where(
                    agent_turns.c.id == lease.turn_id,
                    agent_turns.c.lease_owner == lease.owner_id,
                )
                .values(lease_owner=None, lease_expires_at=None)
            )
