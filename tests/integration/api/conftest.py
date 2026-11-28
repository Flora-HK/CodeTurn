import asyncio

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from tests.integration.database.conftest import DATABASE_URL, alembic


@pytest.fixture(scope="session", autouse=True)
def migrated_api_database() -> None:
    alembic("upgrade", "head")


@pytest.fixture(autouse=True)
def clean_api_database() -> None:
    async def clean() -> None:
        engine = create_async_engine(DATABASE_URL)
        try:
            async with engine.begin() as connection:
                await connection.execute(
                    text(
                        "TRUNCATE agent_events, agent_checkpoints, agent_artifacts, "
                        "agent_idempotency_keys, agent_runs CASCADE"
                    )
                )
        finally:
            await engine.dispose()

    asyncio.run(clean())
