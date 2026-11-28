from uuid import UUID

from pydantic import TypeAdapter
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from repairpilot.adapters.database.tables import (
    AGENT_CHECKPOINTS_TABLE,
    AGENT_EVENTS_TABLE,
    AgentCheckpointRow,
    AgentEventRow,
    AgentRunRow,
)
from repairpilot.domain.checkpoint import Checkpoint
from repairpilot.domain.errors import CheckpointInvalid, EventSequenceConflict
from repairpilot.domain.events import AgentEvent
from repairpilot.domain.workspace import WorkspaceRef

_AGENT_EVENT_ADAPTER = TypeAdapter(AgentEvent)


class PostgresEventStore:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
    ) -> None:
        self._session_factory = session_factory

    async def append(
        self,
        event: AgentEvent,
        *,
        expected_last_sequence: int,
    ) -> None:
        async with self._session_factory() as session:
            current = await session.scalar(
                select(AGENT_EVENTS_TABLE.c.sequence)
                .where(AGENT_EVENTS_TABLE.c.run_id == event.run_id)
                .order_by(AGENT_EVENTS_TABLE.c.sequence.desc())
                .limit(1)
            )
            current_sequence = int(current or 0)
            if current_sequence != expected_last_sequence:
                raise EventSequenceConflict("event sequence conflict")
            session.add(
                AgentEventRow(
                    event_id=event.event_id,
                    run_id=event.run_id,
                    sequence=event.sequence,
                    type=event.type,
                    schema_version=event.schema_version,
                    created_at=event.created_at,
                    payload=event.payload.model_dump(mode="json"),
                    causation_id=event.causation_id,
                    correlation_id=event.correlation_id,
                )
            )
            try:
                await session.commit()
            except IntegrityError as exc:
                await session.rollback()
                raise EventSequenceConflict("event sequence conflict") from exc

    async def list_events(
        self,
        run_id: UUID,
        *,
        after_sequence: int = 0,
        limit: int = 100,
    ) -> tuple[AgentEvent, ...]:
        async with self._session_factory() as session:
            rows = (
                await session.scalars(
                    select(AgentEventRow)
                    .where(
                        AGENT_EVENTS_TABLE.c.run_id == run_id,
                        AGENT_EVENTS_TABLE.c.sequence > after_sequence,
                    )
                    .order_by(AGENT_EVENTS_TABLE.c.sequence)
                    .limit(limit)
                )
            ).all()
        return tuple(
            _AGENT_EVENT_ADAPTER.validate_python(
                {
                    "event_id": row.event_id,
                    "run_id": row.run_id,
                    "sequence": row.sequence,
                    "type": row.type,
                    "schema_version": row.schema_version,
                    "created_at": row.created_at,
                    "payload": row.payload,
                    "causation_id": row.causation_id,
                    "correlation_id": row.correlation_id,
                }
            )
            for row in rows
        )

    async def latest_checkpoint(self, run_id: UUID) -> Checkpoint | None:
        async with self._session_factory() as session:
            row = await session.scalar(
                select(AgentCheckpointRow)
                .where(AGENT_CHECKPOINTS_TABLE.c.run_id == run_id)
                .order_by(AGENT_CHECKPOINTS_TABLE.c.version.desc())
                .limit(1)
            )
        if row is None:
            return None
        return Checkpoint.model_validate(
            {
                "checkpoint_id": row.checkpoint_id,
                "run_id": row.run_id,
                "checkpoint_version": row.checkpoint_version,
                "version": row.version,
                "last_event_sequence": row.last_event_sequence,
                "next_step": row.next_step,
                "completed_tool_call_ids": tuple(
                    UUID(value) for value in row.completed_tool_call_ids
                ),
                "workspace_ref": row.workspace_ref,
                "context_summary_artifact_id": row.context_summary_artifact_id,
                "last_test_status": row.last_test_status,
                "created_at": row.created_at,
            }
        )

    async def save_checkpoint(self, checkpoint: Checkpoint) -> None:
        async with self._session_factory() as session:
            event_exists = await session.scalar(
                select(AGENT_EVENTS_TABLE.c.event_id).where(
                    AGENT_EVENTS_TABLE.c.run_id == checkpoint.run_id,
                    AGENT_EVENTS_TABLE.c.sequence == checkpoint.last_event_sequence,
                )
            )
            if event_exists is None:
                raise CheckpointInvalid("checkpoint references an uncommitted event")
            run_row = await session.get(AgentRunRow, checkpoint.run_id)
            if run_row is None:
                raise CheckpointInvalid("checkpoint run does not exist")
            workspace = WorkspaceRef.model_validate(run_row.workspace_ref)
            if workspace != checkpoint.workspace_ref:
                raise CheckpointInvalid("checkpoint workspace does not match run")
            latest_version = await session.scalar(
                select(AGENT_CHECKPOINTS_TABLE.c.version)
                .where(AGENT_CHECKPOINTS_TABLE.c.run_id == checkpoint.run_id)
                .order_by(AGENT_CHECKPOINTS_TABLE.c.version.desc())
                .limit(1)
            )
            if latest_version is not None and checkpoint.version <= latest_version:
                raise CheckpointInvalid("checkpoint version is not monotonic")
            session.add(
                AgentCheckpointRow(
                    checkpoint_id=checkpoint.checkpoint_id,
                    run_id=checkpoint.run_id,
                    checkpoint_version=checkpoint.checkpoint_version,
                    version=checkpoint.version,
                    last_event_sequence=checkpoint.last_event_sequence,
                    next_step=checkpoint.next_step,
                    completed_tool_call_ids=[
                        str(value) for value in checkpoint.completed_tool_call_ids
                    ],
                    workspace_ref=checkpoint.workspace_ref.model_dump(mode="json"),
                    context_summary_artifact_id=checkpoint.context_summary_artifact_id,
                    last_test_status=checkpoint.last_test_status.value,
                    created_at=checkpoint.created_at,
                )
            )
            try:
                await session.commit()
            except IntegrityError as exc:
                await session.rollback()
                raise CheckpointInvalid("checkpoint already exists") from exc
