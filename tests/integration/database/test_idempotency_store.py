import asyncio
from datetime import UTC, datetime

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from repairpilot.adapters.database.idempotency_store import PostgresIdempotencyStore
from repairpilot.adapters.database.run_store import PostgresRunStore
from repairpilot.ports.idempotency_store import IdempotencyDecision
from tests.support.factories import make_run

pytestmark = pytest.mark.integration
NOW = datetime(2026, 11, 28, 12, tzinfo=UTC)
KEY = "idempotency-key-0001"
HASH = "a" * 64


def test_claim_is_unique_and_replays_completed_result(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        store = PostgresIdempotencyStore(session_factory)
        run = make_run()
        await PostgresRunStore(session_factory).save(run, expected_version=None)
        first = await store.claim("CREATE_RUN", KEY, HASH, now=NOW)
        assert first.decision is IdempotencyDecision.CLAIMED

        await store.complete(
            "CREATE_RUN",
            KEY,
            run_id=run.id,
            result_json={"id": str(run.id), "status": "COMPLETED"},
            error_code=None,
            now=NOW,
        )
        replay = await store.claim("CREATE_RUN", KEY, HASH, now=NOW)

        assert replay.decision is IdempotencyDecision.REPLAY
        assert replay.result_json == {"id": str(run.id), "status": "COMPLETED"}

    asyncio.run(scenario())


def test_same_key_different_hash_is_conflict(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        store = PostgresIdempotencyStore(session_factory)
        await store.claim("CREATE_RUN", KEY, HASH, now=NOW)

        conflict = await store.claim("CREATE_RUN", KEY, "b" * 64, now=NOW)

        assert conflict.decision is IdempotencyDecision.CONFLICT

    asyncio.run(scenario())


def test_concurrent_claim_returns_one_owner(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        stores = (PostgresIdempotencyStore(session_factory) for _ in range(2))
        results = await asyncio.gather(
            *(store.claim("CREATE_RUN", KEY, HASH, now=NOW) for store in stores)
        )

        assert sorted(item.decision.value for item in results) == [
            "CLAIMED",
            "IN_PROGRESS",
        ]

    asyncio.run(scenario())


def test_abandon_removes_in_progress_claim(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> None:
        store = PostgresIdempotencyStore(session_factory)
        await store.claim("CREATE_RUN", KEY, HASH, now=NOW)

        await store.abandon("CREATE_RUN", KEY)

        reclaimed = await store.claim("CREATE_RUN", KEY, HASH, now=NOW)
        assert reclaimed.decision is IdempotencyDecision.CLAIMED

    asyncio.run(scenario())
