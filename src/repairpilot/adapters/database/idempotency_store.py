from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from repairpilot.adapters.database.tables import (
    AGENT_IDEMPOTENCY_KEYS_TABLE,
    AgentIdempotencyKeyRow,
)
from repairpilot.ports.idempotency_store import IdempotencyClaim, IdempotencyDecision


class PostgresIdempotencyStore:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def claim(
        self,
        scope: str,
        key: str,
        request_hash: str,
        *,
        now: datetime,
    ) -> IdempotencyClaim:
        async with self._session_factory() as session:
            existing = await self._get(session, scope, key)
            if existing is not None:
                return self._decision(existing, request_hash)

            session.add(
                AgentIdempotencyKeyRow(
                    scope=scope,
                    idempotency_key=key,
                    request_hash=request_hash,
                    run_id=None,
                    state="IN_PROGRESS",
                    created_at=now,
                )
            )
            try:
                await session.commit()
            except IntegrityError:
                await session.rollback()
            else:
                return IdempotencyClaim(IdempotencyDecision.CLAIMED)

        async with self._session_factory() as session:
            existing = await self._get(session, scope, key)
            if existing is None:
                raise RuntimeError("idempotency claim disappeared")
            return self._decision(existing, request_hash)

    async def complete(
        self,
        scope: str,
        key: str,
        *,
        run_id: UUID | None,
        result_json: dict[str, Any] | None,
        error_code: str | None,
        now: datetime,
    ) -> None:
        async with self._session_factory() as session:
            result = await session.execute(
                update(AGENT_IDEMPOTENCY_KEYS_TABLE)
                .where(
                    AGENT_IDEMPOTENCY_KEYS_TABLE.c.scope == scope,
                    AGENT_IDEMPOTENCY_KEYS_TABLE.c.idempotency_key == key,
                    AGENT_IDEMPOTENCY_KEYS_TABLE.c.state == "IN_PROGRESS",
                )
                .values(
                    run_id=run_id,
                    state="COMPLETED",
                    result_json=result_json,
                    error_code=error_code,
                    completed_at=now,
                )
                .returning(AGENT_IDEMPOTENCY_KEYS_TABLE.c.scope)
            )
            if result.scalar_one_or_none() is None:
                await session.rollback()
                raise ValueError("idempotency claim is not in progress")
            await session.commit()

    async def abandon(self, scope: str, key: str) -> None:
        async with self._session_factory() as session:
            await session.execute(
                delete(AGENT_IDEMPOTENCY_KEYS_TABLE).where(
                    AGENT_IDEMPOTENCY_KEYS_TABLE.c.scope == scope,
                    AGENT_IDEMPOTENCY_KEYS_TABLE.c.idempotency_key == key,
                    AGENT_IDEMPOTENCY_KEYS_TABLE.c.state == "IN_PROGRESS",
                )
            )
            await session.commit()

    async def _get(
        self,
        session: AsyncSession,
        scope: str,
        key: str,
    ) -> AgentIdempotencyKeyRow | None:
        return await session.scalar(
            select(AgentIdempotencyKeyRow).where(
                AGENT_IDEMPOTENCY_KEYS_TABLE.c.scope == scope,
                AGENT_IDEMPOTENCY_KEYS_TABLE.c.idempotency_key == key,
            )
        )

    def _decision(
        self,
        row: AgentIdempotencyKeyRow,
        request_hash: str,
    ) -> IdempotencyClaim:
        if row.request_hash != request_hash:
            return IdempotencyClaim(IdempotencyDecision.CONFLICT)
        if row.state == "COMPLETED":
            return IdempotencyClaim(
                IdempotencyDecision.REPLAY,
                result_json=row.result_json,
                error_code=row.error_code,
            )
        return IdempotencyClaim(IdempotencyDecision.IN_PROGRESS)
