"""long term memory

Revision ID: 20261211_04
Revises: 20261129_03
Create Date: 2026-12-11 23:27:33.348455
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261211_04"
down_revision: str | None = "20261129_03"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "agent_memories",
        sa.Column("memory_id", sa.Uuid(), nullable=False),
        sa.Column("namespace", sa.String(length=512), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("content", sa.String(length=32_000), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("source_kind", sa.String(length=32), nullable=False),
        sa.Column("verification", sa.String(length=32), nullable=False),
        sa.Column("sensitivity", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_to", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "supersedes",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column("superseded_by", sa.Uuid(), nullable=True),
        sa.Column("current_revision", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "current_revision >= 1",
            name="ck_agent_memories_revision",
        ),
        sa.CheckConstraint(
            "valid_to IS NULL OR valid_to >= valid_from",
            name="ck_agent_memories_validity",
        ),
        sa.PrimaryKeyConstraint("memory_id"),
    )
    op.create_index(
        "ix_agent_memories_content_fts",
        "agent_memories",
        [sa.literal_column("to_tsvector('simple', content)")],
        unique=False,
        postgresql_using="gin",
    )
    op.create_index(
        "ix_agent_memories_namespace_status",
        "agent_memories",
        ["namespace", "status", "kind"],
        unique=False,
    )
    op.create_table(
        "agent_memory_revisions",
        sa.Column("memory_id", sa.Uuid(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("content", sa.String(length=32_000), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "revision >= 1",
            name="ck_agent_memory_revisions_revision",
        ),
        sa.ForeignKeyConstraint(
            ["memory_id"],
            ["agent_memories.memory_id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("memory_id", "revision"),
    )
    op.create_table(
        "agent_memory_sources",
        sa.Column("memory_id", sa.Uuid(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("source_event_id", sa.Uuid(), nullable=True),
        sa.Column("source_artifact_id", sa.Uuid(), nullable=True),
        sa.Column("source_hash", sa.String(length=64), nullable=False),
        sa.CheckConstraint(
            "ordinal >= 0",
            name="ck_agent_memory_sources_ordinal",
        ),
        sa.CheckConstraint(
            "source_event_id IS NOT NULL OR source_artifact_id IS NOT NULL",
            name="ck_agent_memory_sources_reference",
        ),
        sa.ForeignKeyConstraint(
            ["memory_id", "revision"],
            [
                "agent_memory_revisions.memory_id",
                "agent_memory_revisions.revision",
            ],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("memory_id", "revision", "ordinal"),
    )


def downgrade() -> None:
    op.drop_table("agent_memory_sources")
    op.drop_table("agent_memory_revisions")
    op.drop_index(
        "ix_agent_memories_namespace_status",
        table_name="agent_memories",
    )
    op.drop_index(
        "ix_agent_memories_content_fts",
        table_name="agent_memories",
    )
    op.drop_table("agent_memories")
