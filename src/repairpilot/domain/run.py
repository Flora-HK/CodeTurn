from typing import Annotated
from uuid import UUID

from pydantic import Field, computed_field, model_validator

from repairpilot.domain.base import DomainModel, UtcDateTime
from repairpilot.domain.budgets import BudgetUsage, RunBudget
from repairpilot.domain.enums import (
    AcceptanceKind,
    RunStatus,
    TestStatus,
    WorkspaceState,
)
from repairpilot.domain.errors import ErrorCode, InvalidTransition
from repairpilot.domain.tooling import ApprovalArgumentsPreview
from repairpilot.domain.workspace import PathValue, WorkspaceRef

CommandArgument = Annotated[str, Field(min_length=1, max_length=4_096)]
TERMINAL_STATUSES = frozenset({RunStatus.COMPLETED, RunStatus.FAILED, RunStatus.CANCELLED})


class RunSpec(DomainModel):
    task: str = Field(min_length=1, max_length=8_000)
    repo_ref: str = Field(min_length=1, max_length=1_024)
    base_commit: str | None = Field(default=None, max_length=128)
    test_command: tuple[CommandArgument, ...] = Field(min_length=1, max_length=64)
    allowed_paths: tuple[PathValue, ...] = Field(default=(), max_length=1_000)
    provider_profile: str = Field(min_length=1, max_length=128)


class ApprovalRequest(DomainModel):
    request_id: UUID
    tool_call_id: UUID
    tool_name: str = Field(min_length=1, max_length=128)
    arguments_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    arguments_preview: ApprovalArgumentsPreview | None = None
    reason: str = Field(min_length=1, max_length=8_000)
    requested_at: UtcDateTime


class RunOutcome(DomainModel):
    summary: str = Field(min_length=1, max_length=8_000)
    acceptance_kind: AcceptanceKind | None = None
    test_status: TestStatus = TestStatus.UNKNOWN
    patch_artifact_id: UUID | None = None
    error_code: ErrorCode | None = None


class AgentRun(DomainModel):
    id: UUID
    status: RunStatus
    spec: RunSpec
    budget: RunBudget
    budget_usage: BudgetUsage = BudgetUsage()
    workspace_ref: WorkspaceRef
    last_event_sequence: int = Field(default=0, ge=0)
    version: int = Field(default=1, gt=0)
    created_at: UtcDateTime
    updated_at: UtcDateTime
    completed_at: UtcDateTime | None = None
    failure_code: ErrorCode | None = None
    no_progress_streak: int = Field(default=0, ge=0)
    pending_approval: ApprovalRequest | None = None
    outcome: RunOutcome | None = None

    @computed_field
    @property
    def current_step(self) -> int:
        return self.budget_usage.steps_completed

    @computed_field
    @property
    def tool_call_count(self) -> int:
        return self.budget_usage.tool_calls_completed

    @model_validator(mode="after")
    def validate_terminal_state(self) -> AgentRun:
        if self.updated_at < self.created_at:
            raise ValueError("updated_at cannot precede created_at")
        if self.status is RunStatus.WAITING_APPROVAL:
            if self.pending_approval is None:
                raise ValueError("waiting approval requires pending_approval")
        elif self.pending_approval is not None:
            raise ValueError("pending_approval is only valid while waiting")
        if self.status is RunStatus.FAILED and self.failure_code is None:
            raise ValueError("failed run requires failure_code")
        if self.status is not RunStatus.FAILED and self.failure_code is not None:
            raise ValueError("failure_code is only valid for failed run")
        if self.status in TERMINAL_STATUSES and self.completed_at is None:
            raise ValueError("terminal run requires completed_at")
        if self.status not in TERMINAL_STATUSES and self.completed_at is not None:
            raise ValueError("completed_at is only valid for terminal run")
        return self


def new_run(
    *,
    run_id: UUID,
    spec: RunSpec,
    budget: RunBudget,
    workspace_ref: WorkspaceRef,
    created_at: UtcDateTime,
) -> AgentRun:
    return AgentRun(
        id=run_id,
        status=RunStatus.CREATED,
        spec=spec,
        budget=budget,
        workspace_ref=workspace_ref,
        created_at=created_at,
        updated_at=created_at,
    )


_TRANSITIONS: dict[RunStatus, frozenset[RunStatus]] = {
    RunStatus.CREATED: frozenset(
        {
            RunStatus.RUNNING,
            RunStatus.FAILED,
            RunStatus.CANCELLED,
        }
    ),
    RunStatus.RUNNING: frozenset(
        {
            RunStatus.WAITING_APPROVAL,
            RunStatus.COMPLETED,
            RunStatus.FAILED,
            RunStatus.CANCELLED,
        }
    ),
    RunStatus.WAITING_APPROVAL: frozenset(
        {
            RunStatus.RUNNING,
            RunStatus.FAILED,
            RunStatus.CANCELLED,
        }
    ),
    RunStatus.COMPLETED: frozenset(),
    RunStatus.FAILED: frozenset(),
    RunStatus.CANCELLED: frozenset(),
}


def transition_run(
    run: AgentRun,
    target: RunStatus,
    *,
    at: UtcDateTime,
    expected_version: int,
    failure_code: ErrorCode | None = None,
    pending_approval: ApprovalRequest | None = None,
    outcome: RunOutcome | None = None,
) -> AgentRun:
    if at < run.updated_at:
        raise InvalidTransition("updated_at cannot move backwards")
    if expected_version != run.version:
        raise InvalidTransition("run version conflict")
    if target not in _TRANSITIONS[run.status]:
        raise InvalidTransition(f"run cannot transition from {run.status} to {target}")
    if target is RunStatus.RUNNING and run.workspace_ref.state is not WorkspaceState.READY:
        raise InvalidTransition("run requires a ready workspace")
    if target is RunStatus.WAITING_APPROVAL and pending_approval is None:
        raise InvalidTransition("waiting approval requires pending_approval")
    if target is RunStatus.FAILED and failure_code is None:
        raise InvalidTransition("failed run requires failure_code")
    if target is RunStatus.COMPLETED:
        if outcome is None:
            raise InvalidTransition("completed run requires outcome")
        tested = (
            outcome.acceptance_kind is AcceptanceKind.TESTED
            and outcome.test_status is TestStatus.PASSED
        )
        non_test = outcome.acceptance_kind is AcceptanceKind.NON_TEST
        if not (tested or non_test):
            raise InvalidTransition("completed run requires verification evidence")

    terminal = target in TERMINAL_STATUSES
    return run.model_copy(
        update={
            "status": target,
            "updated_at": at,
            "version": run.version + 1,
            "completed_at": at if terminal else None,
            "failure_code": failure_code,
            "pending_approval": pending_approval,
            "outcome": outcome,
        }
    )


def record_progress(
    run: AgentRun,
    *,
    at: UtcDateTime,
    expected_version: int,
) -> AgentRun:
    if run.status in TERMINAL_STATUSES:
        raise InvalidTransition("terminal run cannot record progress")
    if at < run.updated_at:
        raise InvalidTransition("updated_at cannot move backwards")
    if expected_version != run.version:
        raise InvalidTransition("run version conflict")
    return run.model_copy(
        update={
            "no_progress_streak": 0,
            "updated_at": at,
            "version": run.version + 1,
        }
    )


def record_no_progress(
    run: AgentRun,
    *,
    at: UtcDateTime,
    expected_version: int,
) -> AgentRun:
    if run.status in TERMINAL_STATUSES:
        raise InvalidTransition("terminal run cannot record no progress")
    if at < run.updated_at:
        raise InvalidTransition("updated_at cannot move backwards")
    if expected_version != run.version:
        raise InvalidTransition("run version conflict")
    return run.model_copy(
        update={
            "no_progress_streak": run.no_progress_streak + 1,
            "updated_at": at,
            "version": run.version + 1,
        }
    )


def record_workspace_cleanup(
    run: AgentRun,
    workspace_ref: WorkspaceRef,
    *,
    at: UtcDateTime,
    expected_version: int,
) -> AgentRun:
    if expected_version != run.version:
        raise InvalidTransition("run version conflict")
    if run.status not in TERMINAL_STATUSES:
        raise InvalidTransition("workspace cleanup requires a terminal run")
    if workspace_ref.workspace_id != run.workspace_ref.workspace_id:
        raise InvalidTransition("cleaned workspace does not belong to run")
    if at < run.updated_at:
        raise InvalidTransition("updated_at cannot move backwards")
    return run.model_copy(
        update={
            "workspace_ref": workspace_ref,
            "updated_at": at,
            "version": run.version + 1,
        }
    )
