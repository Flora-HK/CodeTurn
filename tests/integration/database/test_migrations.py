import asyncio

import pytest
from sqlalchemy import inspect
from sqlalchemy.ext.asyncio import create_async_engine

from tests.integration.database.conftest import DATABASE_URL, alembic

pytestmark = pytest.mark.integration


async def table_names() -> set[str]:
    engine = create_async_engine(DATABASE_URL)
    try:
        async with engine.connect() as connection:
            names = await connection.run_sync(lambda sync: inspect(sync).get_table_names())
            return set(names)
    finally:
        await engine.dispose()


def test_initial_migration_upgrades_and_downgrades() -> None:
    alembic("downgrade", "base")
    assert not {
        "agent_sessions",
        "agent_turns",
        "agent_messages",
        "agent_checkpoints",
        "agent_events",
        "agent_artifacts",
    } & asyncio.run(table_names())
    alembic("upgrade", "head")
    assert {
        "agent_sessions",
        "agent_turns",
        "agent_messages",
        "agent_checkpoints",
        "agent_events",
        "agent_artifacts",
    } <= asyncio.run(table_names())

    alembic("downgrade", "base")
    assert not {
        "agent_sessions",
        "agent_turns",
        "agent_messages",
        "agent_events",
        "agent_artifacts",
    } & asyncio.run(table_names())
    alembic("upgrade", "head")
