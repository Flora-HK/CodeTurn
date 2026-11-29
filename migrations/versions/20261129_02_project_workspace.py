"""project session workspace and artifacts

Revision ID: 20261129_02
Revises: 20261129_01
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261129_02"
down_revision: str | None = "20261129_01"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "agent_sessions",
        sa.Column(
            "allowed_paths",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.add_column(
        "agent_sessions",
        sa.Column(
            "test_command",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.add_column(
        "agent_sessions",
        sa.Column(
            "provider_profile",
            sa.String(length=128),
            nullable=False,
            server_default="default",
        ),
    )
    op.create_table(
        "agent_artifacts",
        sa.Column("artifact_id", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("turn_id", sa.Uuid(), nullable=True),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("media_type", sa.String(length=255), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("storage_ref", sa.String(length=255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["agent_sessions.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("artifact_id"),
    )
    op.create_index(
        "ix_agent_artifacts_session_id",
        "agent_artifacts",
        ["session_id"],
        unique=False,
    )
    op.create_index(
        "ix_agent_artifacts_turn_id",
        "agent_artifacts",
        ["turn_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_agent_artifacts_turn_id", table_name="agent_artifacts")
    op.drop_index("ix_agent_artifacts_session_id", table_name="agent_artifacts")
    op.drop_table("agent_artifacts")
    op.drop_column("agent_sessions", "provider_profile")
    op.drop_column("agent_sessions", "test_command")
    op.drop_column("agent_sessions", "allowed_paths")
