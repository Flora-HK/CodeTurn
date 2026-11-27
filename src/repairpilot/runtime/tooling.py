from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from uuid import UUID

from repairpilot.domain.actions import ToolCallAction
from repairpilot.domain.enums import AcceptanceKind, TestStatus
from repairpilot.domain.run import AgentRun
from repairpilot.domain.tooling import Observation


@dataclass(frozen=True, slots=True)
class ToolExecutionResult:
    observation: Observation
    made_progress: bool


@dataclass(frozen=True, slots=True)
class CompletionValidation:
    passed: bool
    summary: str
    acceptance_kind: AcceptanceKind
    test_status: TestStatus
    patch_artifact_id: UUID | None = None


ToolExecutor = Callable[[ToolCallAction], Awaitable[ToolExecutionResult]]
CompletionValidator = Callable[
    [AgentRun, tuple[Observation, ...]],
    Awaitable[CompletionValidation],
]
