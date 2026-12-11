import asyncio

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

pytestmark = pytest.mark.integration


def test_memory_tables_columns_and_indexes_exist(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async def scenario() -> tuple[set[str], dict[str, set[str]], list[str]]:
        async with session_factory() as session:
            table_rows = (
                await session.execute(
                    text(
                        "SELECT tablename FROM pg_tables "
                        "WHERE schemaname = 'public'"
                    )
                )
            ).scalars()
            column_rows = (
                await session.execute(
                    text(
                        "SELECT table_name, column_name "
                        "FROM information_schema.columns "
                        "WHERE table_schema = 'public' "
                        "AND table_name LIKE 'agent_mem%'"
                    )
                )
            ).all()
            index_rows = (
                await session.execute(
                    text(
                        "SELECT indexdef FROM pg_indexes "
                        "WHERE schemaname = 'public' "
                        "AND tablename = 'agent_memories'"
                    )
                )
            ).scalars()
            return (
                set(table_rows),
                {
                    table_name: {
                        column_name
                        for candidate_table, column_name in column_rows
                        if candidate_table == table_name
                    }
                    for table_name, _ in column_rows
                },
                list(index_rows),
            )

    tables, columns, indexes = asyncio.run(scenario())

    assert {
        "agent_memories",
        "agent_memory_revisions",
        "agent_memory_sources",
    } <= tables
    assert {
        "memory_id",
        "namespace",
        "content",
        "content_hash",
        "current_revision",
        "source_kind",
        "supersedes",
        "verification",
        "sensitivity",
        "status",
        "valid_from",
        "valid_to",
    } <= columns["agent_memories"]
    assert {
        "memory_id",
        "revision",
        "content",
        "content_hash",
        "created_at",
    } <= columns["agent_memory_revisions"]
    assert {
        "memory_id",
        "revision",
        "ordinal",
        "source_event_id",
        "source_artifact_id",
        "source_hash",
    } <= columns["agent_memory_sources"]
    assert any(
        "ix_agent_memories_namespace_status" in definition
        for definition in indexes
    )
    assert any(
        "ix_agent_memories_content_fts" in definition
        and "USING gin" in definition
        for definition in indexes
    )
