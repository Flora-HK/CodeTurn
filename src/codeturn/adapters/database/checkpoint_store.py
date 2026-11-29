from uuid import UUID

from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from codeturn.adapters.database.tables import agent_checkpoints
from codeturn.domain.checkpoint import TurnCheckpoint
from codeturn.domain.workspace import WorkspaceRef


class PostgresCheckpointStore:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def save(self, checkpoint: TurnCheckpoint) -> None:
        async with self._session_factory() as db, db.begin():
            await db.execute(
                insert(agent_checkpoints).values(
                    checkpoint_id=checkpoint.checkpoint_id,
                    session_id=checkpoint.session_id,
                    turn_id=checkpoint.turn_id,
                    version=checkpoint.version,
                    last_event_sequence=checkpoint.last_event_sequence,
                    next_step=checkpoint.next_step,
                    completed_tool_call_ids=[
                        str(value) for value in checkpoint.completed_tool_call_ids
                    ],
                    workspace_ref=(
                        checkpoint.workspace_ref.model_dump(mode="json")
                        if checkpoint.workspace_ref is not None
                        else None
                    ),
                    context_summary_artifact_id=checkpoint.context_summary_artifact_id,
                    pending_approval=(
                        checkpoint.pending_approval.model_dump(mode="json")
                        if checkpoint.pending_approval is not None
                        else None
                    ),
                    created_at=checkpoint.created_at,
                )
            )

    async def latest(self, turn_id: UUID) -> TurnCheckpoint | None:
        async with self._session_factory() as db:
            row = (
                (
                    await db.execute(
                        select(agent_checkpoints)
                        .where(agent_checkpoints.c.turn_id == turn_id)
                        .order_by(agent_checkpoints.c.version.desc())
                        .limit(1)
                    )
                )
                .mappings()
                .one_or_none()
            )
        if row is None:
            return None
        return TurnCheckpoint(
            checkpoint_id=row["checkpoint_id"],
            session_id=row["session_id"],
            turn_id=row["turn_id"],
            version=row["version"],
            last_event_sequence=row["last_event_sequence"],
            next_step=row["next_step"],
            completed_tool_call_ids=tuple(UUID(value) for value in row["completed_tool_call_ids"]),
            workspace_ref=(
                WorkspaceRef.model_validate(row["workspace_ref"])
                if row["workspace_ref"] is not None
                else None
            ),
            context_summary_artifact_id=row["context_summary_artifact_id"],
            pending_approval=row["pending_approval"],
            created_at=row["created_at"],
        )
