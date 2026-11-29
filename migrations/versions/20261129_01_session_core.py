"""session core persistence

Revision ID: 20261129_01
Revises: 4f6a1c9d8e21
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261129_01"
down_revision: str | None = "4f6a1c9d8e21"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.rename_table("agent_idempotency_keys", "legacy_repairpilot_agent_idempotency_keys")
    op.rename_table("agent_events", "legacy_repairpilot_agent_events")
    op.rename_table("agent_checkpoints", "legacy_repairpilot_agent_checkpoints")
    op.rename_table("agent_artifacts", "legacy_repairpilot_agent_artifacts")
    op.rename_table("agent_runs", "legacy_repairpilot_agent_runs")

    op.create_table(
        "agent_sessions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("mode", sa.String(length=16), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("repository_ref", sa.String(length=1024), nullable=True),
        sa.Column("base_commit", sa.String(length=128), nullable=True),
        sa.Column("workspace_ref", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("active_turn_id", sa.Uuid(), nullable=True),
        sa.Column("session_context_artifact_id", sa.Uuid(), nullable=True),
        sa.Column("last_event_sequence", sa.Integer(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "agent_turns",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("user_message_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("base_commit", sa.String(length=128), nullable=True),
        sa.Column("result_commit", sa.String(length=128), nullable=True),
        sa.Column("current_step", sa.Integer(), nullable=False),
        sa.Column("tool_call_count", sa.Integer(), nullable=False),
        sa.Column("last_event_sequence", sa.Integer(), nullable=False),
        sa.Column("budget", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("budget_usage", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("pending_approval", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("outcome", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("failure_code", sa.String(length=64), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("lease_owner", sa.Uuid(), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["agent_sessions.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_agent_turns_session_id", "agent_turns", ["session_id"], unique=False)
    op.create_table(
        "agent_messages",
        sa.Column("message_id", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("turn_id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("content", sa.String(length=200_000), nullable=False),
        sa.Column("event_sequence", sa.Integer(), nullable=False),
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
        sa.PrimaryKeyConstraint("message_id"),
        sa.UniqueConstraint(
            "session_id",
            "event_sequence",
            name="uq_codeturn_messages_session_seq",
        ),
    )
    op.create_index("ix_agent_messages_session_id", "agent_messages", ["session_id"], unique=False)
    op.create_table(
        "agent_events",
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("turn_id", sa.Uuid(), nullable=True),
        sa.Column("step_id", sa.Uuid(), nullable=True),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("type", sa.String(length=64), nullable=False),
        sa.Column("schema_version", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("causation_id", sa.Uuid(), nullable=True),
        sa.Column("correlation_id", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["agent_sessions.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("event_id"),
        sa.UniqueConstraint("session_id", "sequence", name="uq_codeturn_events_session_seq"),
    )
    op.create_index("ix_agent_events_session_id", "agent_events", ["session_id"], unique=False)
    op.create_index("ix_agent_events_turn_id", "agent_events", ["turn_id"], unique=False)
    op.create_index("ix_agent_events_step_id", "agent_events", ["step_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_agent_events_step_id", table_name="agent_events")
    op.drop_index("ix_agent_events_turn_id", table_name="agent_events")
    op.drop_index("ix_agent_events_session_id", table_name="agent_events")
    op.drop_table("agent_events")
    op.drop_index("ix_agent_messages_session_id", table_name="agent_messages")
    op.drop_table("agent_messages")
    op.drop_index("ix_agent_turns_session_id", table_name="agent_turns")
    op.drop_table("agent_turns")
    op.drop_table("agent_sessions")

    op.rename_table("legacy_repairpilot_agent_runs", "agent_runs")
    op.rename_table("legacy_repairpilot_agent_artifacts", "agent_artifacts")
    op.rename_table("legacy_repairpilot_agent_checkpoints", "agent_checkpoints")
    op.rename_table("legacy_repairpilot_agent_events", "agent_events")
    op.rename_table("legacy_repairpilot_agent_idempotency_keys", "agent_idempotency_keys")
