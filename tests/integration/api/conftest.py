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
                session_exists = await connection.scalar(
                    text("SELECT to_regclass('public.agent_sessions')")
                )
                if session_exists is not None:
                    await connection.execute(
                        text(
                            "TRUNCATE agent_memory_sources, agent_memory_revisions, "
                            "agent_memories, agent_checkpoints, agent_artifacts, "
                            "agent_events, agent_messages, agent_turns, "
                            "agent_sessions CASCADE"
                        )
                    )
        finally:
            await engine.dispose()

    asyncio.run(clean())
