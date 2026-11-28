from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Column, DateTime, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel

metadata = SQLModel.metadata


class AgentRunRow(SQLModel, table=True):
    __tablename__ = "agent_runs"  # pyright: ignore[reportAssignmentType]

    id: UUID = Field(primary_key=True)
    status: str = Field(sa_column=Column(String(32), nullable=False))
    version: int = Field(sa_column=Column(Integer, nullable=False))
    last_event_sequence: int = Field(sa_column=Column(Integer, nullable=False))
    spec: dict[str, Any] = Field(sa_column=Column(JSONB, nullable=False))
    budget: dict[str, Any] = Field(sa_column=Column(JSONB, nullable=False))
    budget_usage: dict[str, Any] = Field(sa_column=Column(JSONB, nullable=False))
    workspace_ref: dict[str, Any] = Field(sa_column=Column(JSONB, nullable=False))
    no_progress_streak: int = Field(sa_column=Column(Integer, nullable=False))
    pending_approval: dict[str, Any] | None = Field(
        default=None, sa_column=Column(JSONB, nullable=True)
    )
    outcome: dict[str, Any] | None = Field(default=None, sa_column=Column(JSONB, nullable=True))
    created_at: datetime = Field(sa_column=Column(DateTime(timezone=True), nullable=False))
    updated_at: datetime = Field(sa_column=Column(DateTime(timezone=True), nullable=False))
    completed_at: datetime | None = Field(
        default=None, sa_column=Column(DateTime(timezone=True), nullable=True)
    )
    lease_owner: UUID | None = Field(default=None, nullable=True)
    lease_expires_at: datetime | None = Field(
        default=None, sa_column=Column(DateTime(timezone=True), nullable=True)
    )


class AgentEventRow(SQLModel, table=True):
    __tablename__ = "agent_events"  # pyright: ignore[reportAssignmentType]
    __table_args__ = (
        UniqueConstraint(
            "run_id",
            "sequence",
            name="uq_agent_events_run_sequence",
        ),
    )

    event_id: UUID = Field(primary_key=True)
    run_id: UUID = Field(foreign_key="agent_runs.id", index=True)
    sequence: int = Field(sa_column=Column(Integer, nullable=False))
    type: str = Field(sa_column=Column(String(64), nullable=False))
    schema_version: str = Field(sa_column=Column(String(32), nullable=False))
    created_at: datetime = Field(sa_column=Column(DateTime(timezone=True), nullable=False))
    payload: dict[str, Any] = Field(sa_column=Column(JSONB, nullable=False))
    causation_id: UUID | None = Field(default=None, nullable=True)
    correlation_id: UUID | None = Field(default=None, nullable=True)


class AgentCheckpointRow(SQLModel, table=True):
    __tablename__ = "agent_checkpoints"  # pyright: ignore[reportAssignmentType]
    __table_args__ = (
        UniqueConstraint(
            "run_id",
            "version",
            name="uq_agent_checkpoints_run_version",
        ),
    )

    checkpoint_id: UUID = Field(primary_key=True)
    run_id: UUID = Field(foreign_key="agent_runs.id", index=True)
    checkpoint_version: str = Field(sa_column=Column(String(32), nullable=False))
    version: int = Field(sa_column=Column(Integer, nullable=False))
    last_event_sequence: int = Field(sa_column=Column(Integer, nullable=False))
    next_step: int = Field(sa_column=Column(Integer, nullable=False))
    completed_tool_call_ids: list[str] = Field(sa_column=Column(JSONB, nullable=False))
    workspace_ref: dict[str, Any] = Field(sa_column=Column(JSONB, nullable=False))
    context_summary_artifact_id: UUID | None = Field(default=None, nullable=True)
    last_test_status: str = Field(sa_column=Column(String(32), nullable=False))
    created_at: datetime = Field(sa_column=Column(DateTime(timezone=True), nullable=False))


class AgentArtifactRow(SQLModel, table=True):
    __tablename__ = "agent_artifacts"  # pyright: ignore[reportAssignmentType]

    artifact_id: UUID = Field(primary_key=True)
    run_id: UUID = Field(foreign_key="agent_runs.id", index=True)
    kind: str = Field(sa_column=Column(String(32), nullable=False))
    media_type: str = Field(sa_column=Column(String(255), nullable=False))
    size_bytes: int = Field(sa_column=Column(Integer, nullable=False))
    sha256: str = Field(sa_column=Column(String(64), nullable=False))
    storage_ref: str = Field(sa_column=Column(String(1024), nullable=False))
    created_at: datetime = Field(sa_column=Column(DateTime(timezone=True), nullable=False))


class AgentIdempotencyKeyRow(SQLModel, table=True):
    __tablename__ = "agent_idempotency_keys"  # pyright: ignore[reportAssignmentType]

    scope: str = Field(primary_key=True, max_length=128)
    idempotency_key: str = Field(primary_key=True, max_length=128)
    request_hash: str = Field(sa_column=Column(String(64), nullable=False))
    run_id: UUID | None = Field(default=None, foreign_key="agent_runs.id")
    state: str = Field(sa_column=Column(String(32), nullable=False))
    result_json: dict[str, Any] | None = Field(default=None, sa_column=Column(JSONB, nullable=True))
    error_code: str | None = Field(default=None, sa_column=Column(String(64), nullable=True))
    created_at: datetime = Field(sa_column=Column(DateTime(timezone=True), nullable=False))
    completed_at: datetime | None = Field(
        default=None, sa_column=Column(DateTime(timezone=True), nullable=True)
    )


AGENT_RUNS_TABLE = metadata.tables["agent_runs"]
AGENT_EVENTS_TABLE = metadata.tables["agent_events"]
AGENT_CHECKPOINTS_TABLE = metadata.tables["agent_checkpoints"]
AGENT_ARTIFACTS_TABLE = metadata.tables["agent_artifacts"]
AGENT_IDEMPOTENCY_KEYS_TABLE = metadata.tables["agent_idempotency_keys"]
