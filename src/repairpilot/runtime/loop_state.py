from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from uuid import UUID

from repairpilot.domain.checkpoint import Checkpoint
from repairpilot.domain.enums import TestStatus
from repairpilot.domain.run import AgentRun
from repairpilot.domain.tooling import Observation
from repairpilot.runtime.context_models import ContextSummary, ContextToolRecord

CheckpointWriter = Callable[[AgentRun, Checkpoint], Awaitable[None]]


@dataclass(frozen=True, slots=True)
class LoopState:
    observations: tuple[Observation, ...]
    records: tuple[ContextToolRecord, ...]
    context_summary: ContextSummary | None
    context_summary_artifact_id: UUID | None
    completed_tool_call_ids: frozenset[UUID]
    last_test_status: TestStatus
    next_step: int = 0

    @classmethod
    def empty(cls) -> LoopState:
        return cls(
            observations=(),
            records=(),
            context_summary=None,
            context_summary_artifact_id=None,
            completed_tool_call_ids=frozenset(),
            last_test_status=TestStatus.UNKNOWN,
        )


LoopCheckpointState = LoopState
