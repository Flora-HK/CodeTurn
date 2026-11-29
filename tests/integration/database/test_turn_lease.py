import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from codeturn.adapters.database.lease_store import PostgresLeaseStore
from codeturn.adapters.database.session_store import PostgresSessionRepository
from codeturn.adapters.model.mock import ScriptedModelProvider
from codeturn.application.session_service import SessionService

pytestmark = pytest.mark.integration
NOW = datetime(2026, 11, 29, 12, tzinfo=UTC)


class Clock:
    def __init__(self) -> None:
        self.value = NOW

    def __call__(self) -> datetime:
        self.value += timedelta(microseconds=1)
        return self.value


def ids():
    value = 1200

    def next_id() -> UUID:
        nonlocal value
        value += 1
        return UUID(int=value)

    return next_id


def test_turn_lease_is_exclusive_renewable_and_releasable(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        repository = PostgresSessionRepository(session_factory)
        service = SessionService(
            repository=repository,
            provider=ScriptedModelProvider(()),
            clock=Clock(),
            id_factory=ids(),
            run_scheduled_turns=False,
        )
        session = await service.create_session(
            mode="CHAT",
            title="Lease",
            idempotency_key="create-lease-session-0001",
        )
        sent = await service.send_message(
            session.id,
            content="Queue without execution",
            expected_session_version=session.version,
            idempotency_key="send-lease-message-0001",
        )
        leases = PostgresLeaseStore(session_factory)
        first = await leases.acquire(
            sent.turn.id,
            UUID(int=1301),
            now=NOW,
            ttl_seconds=60,
        )
        denied = await leases.acquire(
            sent.turn.id,
            UUID(int=1302),
            now=NOW,
            ttl_seconds=60,
        )
        assert first is not None
        assert denied is None
        assert await leases.renew(
            first,
            now=NOW + timedelta(seconds=10),
            ttl_seconds=60,
        )
        await leases.release(first)
        replacement = await leases.acquire(
            sent.turn.id,
            UUID(int=1303),
            now=NOW + timedelta(seconds=11),
            ttl_seconds=60,
        )
        assert replacement is not None

    asyncio.run(scenario())
