from typing import Any
from uuid import UUID

from sqlalchemy import and_, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from repairpilot.adapters.database.tables import AGENT_RUNS_TABLE, AgentRunRow
from repairpilot.domain.enums import RunStatus
from repairpilot.domain.errors import RunVersionConflict
from repairpilot.domain.run import AgentRun
from repairpilot.ports.run_store import RunCursor, RunPage


class PostgresRunStore:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
    ) -> None:
        self._session_factory = session_factory

    async def save(
        self,
        run: AgentRun,
        *,
        expected_version: int | None,
    ) -> None:
        values = self._values(run)
        async with self._session_factory() as session:
            if expected_version is None:
                session.add(AgentRunRow(**values))
                try:
                    await session.commit()
                except IntegrityError as exc:
                    await session.rollback()
                    raise RunVersionConflict("run already exists") from exc
                return

            result = await session.execute(
                update(AGENT_RUNS_TABLE)
                .where(
                    AGENT_RUNS_TABLE.c.id == run.id,
                    AGENT_RUNS_TABLE.c.version == expected_version,
                )
                .values(**values)
                .returning(AGENT_RUNS_TABLE.c.id)
            )
            if result.first() is None:
                await session.rollback()
                raise RunVersionConflict("run version conflict")
            await session.commit()

    async def get(self, run_id: UUID) -> AgentRun | None:
        async with self._session_factory() as session:
            row = await session.get(AgentRunRow, run_id)
        if row is None:
            return None
        return self._run_from_row(row)

    async def list_runs(
        self,
        *,
        status: RunStatus | None,
        limit: int,
        cursor: RunCursor | None,
    ) -> RunPage:
        query = select(AgentRunRow)
        if status is not None:
            query = query.where(AGENT_RUNS_TABLE.c.status == status.value)
        if cursor is not None:
            query = query.where(
                or_(
                    AGENT_RUNS_TABLE.c.updated_at < cursor.updated_at,
                    and_(
                        AGENT_RUNS_TABLE.c.updated_at == cursor.updated_at,
                        AGENT_RUNS_TABLE.c.id < cursor.run_id,
                    ),
                )
            )
        query = query.order_by(
            AGENT_RUNS_TABLE.c.updated_at.desc(),
            AGENT_RUNS_TABLE.c.id.desc(),
        ).limit(limit + 1)
        async with self._session_factory() as session:
            rows = tuple((await session.scalars(query)).all())
        has_more = len(rows) > limit
        selected = rows[:limit]
        items = tuple(self._run_from_row(row) for row in selected)
        next_cursor = (
            RunCursor(
                updated_at=items[-1].updated_at,
                run_id=items[-1].id,
            )
            if has_more and items
            else None
        )
        return RunPage(items=items, next_cursor=next_cursor)

    def _run_from_row(self, row: AgentRunRow) -> AgentRun:
        return AgentRun.model_validate(
            {
                "id": row.id,
                "status": row.status,
                "spec": row.spec,
                "budget": row.budget,
                "budget_usage": row.budget_usage,
                "workspace_ref": row.workspace_ref,
                "last_event_sequence": row.last_event_sequence,
                "version": row.version,
                "created_at": row.created_at,
                "updated_at": row.updated_at,
                "completed_at": row.completed_at,
                "failure_code": (
                    row.outcome.get("error_code")
                    if row.status == "FAILED" and row.outcome
                    else None
                ),
                "no_progress_streak": row.no_progress_streak,
                "pending_approval": row.pending_approval,
                "outcome": row.outcome,
            }
        )

    def _values(self, run: AgentRun) -> dict[str, Any]:
        dumped = run.model_dump(mode="json")
        return {
            "id": run.id,
            "status": run.status.value,
            "version": run.version,
            "last_event_sequence": run.last_event_sequence,
            "spec": dumped["spec"],
            "budget": dumped["budget"],
            "budget_usage": dumped["budget_usage"],
            "workspace_ref": dumped["workspace_ref"],
            "no_progress_streak": run.no_progress_streak,
            "pending_approval": dumped["pending_approval"],
            "outcome": dumped["outcome"],
            "created_at": run.created_at,
            "updated_at": run.updated_at,
            "completed_at": run.completed_at,
        }
