from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from repairpilot.domain.enums import (
    AcceptanceKind,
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
    outcome: RunOutcomeResponse | None
    failure_code: ErrorCode | None
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None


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
