from typing import Protocol, runtime_checkable
from uuid import UUID

from repairpilot.domain.run import AgentRun


@runtime_checkable
class RunStore(Protocol):
    async def save(
        self,
        run: AgentRun,
        *,
        expected_version: int | None,
    ) -> None: ...

    async def get(self, run_id: UUID) -> AgentRun | None: ...
