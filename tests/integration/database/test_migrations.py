import asyncio
import os
import subprocess

import pytest
from sqlalchemy import inspect
from sqlalchemy.ext.asyncio import create_async_engine

from tests.integration.database.conftest import DATABASE_URL

pytestmark = pytest.mark.integration


def alembic(*args: str) -> None:
    env = {**os.environ, "REPAIRPILOT_DATABASE_URL": DATABASE_URL}
    subprocess.run(
        ("uv", "run", "alembic", *args),
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
    )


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
        "agent_runs",
        "agent_events",
        "agent_checkpoints",
        "agent_artifacts",
    } & asyncio.run(table_names())

    alembic("upgrade", "head")
    assert {
        "agent_runs",
        "agent_events",
        "agent_checkpoints",
        "agent_artifacts",
    } <= asyncio.run(table_names())

    alembic("downgrade", "base")
    assert not {
        "agent_runs",
        "agent_events",
        "agent_checkpoints",
        "agent_artifacts",
    } & asyncio.run(table_names())
