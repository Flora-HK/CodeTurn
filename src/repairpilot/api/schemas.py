from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from repairpilot.application.runs import (
    CreateRunCommand,
    RepositoryKind,
    RepositorySelection,
)
from repairpilot.domain.budgets import RunBudget
from repairpilot.domain.enums import (
    AcceptanceKind,
    ApprovalDecision,
    RunStatus,
    TestStatus,
    WorkspaceState,
)
from repairpilot.domain.errors import ErrorCode


class ApiModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class BudgetResponse(ApiModel):
    max_steps: int
    max_tool_calls: int
    max_input_tokens: int
    max_output_tokens: int
    max_cost_usd: Decimal
    max_wall_time_seconds: int
    no_progress_limit: int


class BudgetUsageResponse(ApiModel):
    steps_completed: int
    tool_calls_completed: int
    input_tokens: int
    output_tokens: int
    cost_usd: Decimal
    elapsed_seconds: int


class RunOutcomeResponse(ApiModel):
    summary: str
    acceptance_kind: AcceptanceKind | None = None
    test_status: TestStatus
    patch_artifact_id: UUID | None = None
    error_code: ErrorCode | None = None


class PendingApprovalResponse(ApiModel):
    approval_request_id: UUID
    tool_call_id: UUID
    tool_name: str
    arguments_digest: str
    arguments_preview: dict[str, Any] | None = None
    reason: str
    requested_at: datetime


class RunResponse(ApiModel):
    id: UUID
    status: RunStatus
    version: int
    task_summary: str
    repository_ref: str
    base_commit: str | None
    test_command: tuple[str, ...]
    provider_profile: str
    current_step: int
    tool_call_count: int
    last_event_sequence: int
    budget: BudgetResponse
    budget_usage: BudgetUsageResponse
    workspace_state: WorkspaceState
    pending_approval: PendingApprovalResponse | None = None
    outcome: RunOutcomeResponse | None
    failure_code: ErrorCode | None
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None


class RunListResponse(ApiModel):
    items: tuple[RunResponse, ...]
    next_cursor: str | None = None


class EventResponse(ApiModel):
    event_id: UUID
    run_id: UUID
    sequence: int
    type: str
    schema_version: str
    created_at: datetime
    causation_id: UUID | None = None
    correlation_id: UUID | None = None
    payload: dict[str, Any]


class ArtifactResponse(ApiModel):
    artifact_id: UUID
    run_id: UUID
    kind: str
    media_type: str
    size_bytes: int
    sha256: str
    created_at: datetime


class ErrorDetail(ApiModel):
    code: str
    message: str
    request_id: str
    details: dict[str, Any]


class ErrorResponse(ApiModel):
    error: ErrorDetail


class RepositoryRequest(ApiModel):
    kind: RepositoryKind
    fixture_id: str | None = Field(default=None, max_length=1_024)
    path: str | None = Field(default=None, max_length=1_024)

    @model_validator(mode="after")
    def validate_selection(self) -> RepositoryRequest:
        if self.kind is RepositoryKind.FIXTURE and not self.fixture_id:
            raise ValueError("fixture_id is required for FIXTURE")
        if self.kind is RepositoryKind.LOCAL_PATH and not self.path:
            raise ValueError("path is required for LOCAL_PATH")
        return self


class BudgetRequest(ApiModel):
    max_steps: int = Field(default=8, gt=0)
    max_tool_calls: int = Field(default=12, gt=0)
    max_input_tokens: int = Field(default=40_000, gt=0)
    max_output_tokens: int = Field(default=8_000, gt=0)
    max_cost_usd: Decimal = Field(default=Decimal("0.25"), ge=0)
    max_wall_time_seconds: int = Field(default=900, gt=0)
    no_progress_limit: int = Field(default=3, gt=0)


class CreateRunRequest(ApiModel):
    task: str = Field(min_length=1, max_length=8_000)
    repository: RepositoryRequest
    base_commit: str | None = Field(default=None, max_length=128)
    test_command: tuple[str, ...] = Field(min_length=1, max_length=64)
    allowed_paths: tuple[str, ...] = Field(default=(), max_length=1_000)
    budget: BudgetRequest = BudgetRequest()
    provider_profile: str = Field(default="mock", min_length=1, max_length=128)

    def to_command(self, *, local_path: Path | None = None) -> CreateRunCommand:
        repository = RepositorySelection(
            kind=self.repository.kind,
            fixture_id=self.repository.fixture_id,
            path=(str(local_path) if local_path is not None else self.repository.path),
        )
        return CreateRunCommand(
            repository=repository,
            task=self.task,
            base_commit=self.base_commit,
            test_command=self.test_command,
            allowed_paths=self.allowed_paths,
            budget=RunBudget.model_validate(self.budget.model_dump(mode="json")),
            provider_profile=self.provider_profile,
        )


class CancelRunRequest(ApiModel):
    expected_run_version: int = Field(gt=0)
    reason: str = Field(default="user_requested", min_length=1, max_length=8_000)


class ResumeRunRequest(ApiModel):
    expected_run_version: int = Field(gt=0)


class ApprovalDecisionRequest(ApiModel):
    approval_request_id: UUID
    decision: ApprovalDecision
    expected_run_version: int = Field(gt=0)
    reason: str = Field(min_length=1, max_length=8_000)
