from dataclasses import dataclass
from datetime import datetime
from typing import Protocol, runtime_checkable
from uuid import UUID

from repairpilot.domain.enums import RunStatus
from repairpilot.domain.run import AgentRun


@dataclass(frozen=True, slots=True)
class RunCursor:
    updated_at: datetime
    run_id: UUID


@dataclass(frozen=True, slots=True)
class RunPage:
    items: tuple[AgentRun, ...]
    next_cursor: RunCursor | None


@runtime_checkable
class RunStore(Protocol):
    async def save(
        self,
        run: AgentRun,
        *,
        expected_version: int | None,
    ) -> None: ...

    async def get(self, run_id: UUID) -> AgentRun | None: ...

    async def list_runs(
        self,
        *,
        status: RunStatus | None,
        limit: int,
        cursor: RunCursor | None,
    ) -> RunPage: ...
