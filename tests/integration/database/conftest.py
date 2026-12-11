import asyncio
import os
import subprocess
from collections.abc import Iterator

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

DATABASE_URL = os.environ.get(
    "CODETURN_DATABASE_URL",
    os.environ.get(
        "REPAIRPILOT_DATABASE_URL",
        "postgresql+asyncpg://repairpilot:repairpilot@127.0.0.1:5433/repairpilot_test",
    ),
)


def alembic(*args: str) -> None:
    env = {**os.environ, "CODETURN_DATABASE_URL": DATABASE_URL}
    subprocess.run(
        ("uv", "run", "alembic", *args),
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
    )


@pytest.fixture(scope="session", autouse=True)
def migrated_database() -> None:
    alembic("upgrade", "head")


@pytest.fixture
def session_factory() -> Iterator[async_sessionmaker[AsyncSession]]:
    engine = create_async_engine(DATABASE_URL, poolclass=NullPool)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        yield factory
    finally:
        asyncio.run(engine.dispose())


@pytest.fixture(autouse=True)
def clean_database() -> None:
    async def clean() -> None:
        engine = create_async_engine(DATABASE_URL, poolclass=NullPool)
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
