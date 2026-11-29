"""approval checkpoints

Revision ID: 20261129_03
Revises: 20261129_02
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261129_03"
down_revision: str | None = "20261129_02"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "agent_checkpoints",
        sa.Column("checkpoint_id", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("turn_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("last_event_sequence", sa.Integer(), nullable=False),
        sa.Column("next_step", sa.Integer(), nullable=False),
        sa.Column(
            "completed_tool_call_ids",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column("workspace_ref", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("context_summary_artifact_id", sa.Uuid(), nullable=True),
        sa.Column(
            "pending_approval",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["agent_sessions.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["turn_id"],
            ["agent_turns.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("checkpoint_id"),
        sa.UniqueConstraint(
            "turn_id",
            "version",
            name="uq_codeturn_checkpoints_turn_version",
        ),
    )
    op.create_index(
        "ix_agent_checkpoints_session_id",
        "agent_checkpoints",
        ["session_id"],
        unique=False,
    )
    op.create_index(
        "ix_agent_checkpoints_turn_id",
        "agent_checkpoints",
        ["turn_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_agent_checkpoints_turn_id", table_name="agent_checkpoints")
    op.drop_index("ix_agent_checkpoints_session_id", table_name="agent_checkpoints")
    op.drop_table("agent_checkpoints")
