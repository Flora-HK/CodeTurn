from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from codeturn.domain.budgets import BudgetUsage, TurnBudget
from codeturn.domain.enums import (
    ApprovalDecision,
    ArtifactKind,
    EventType,
    MessageRole,
    SessionMode,
    SessionStatus,
    StepPhase,
    TurnStatus,
    WorkspaceState,
)
from codeturn.domain.memory import (
    MemoryKind,
    MemoryRecord,
    MemorySourceKind,
    MemoryStatus,
)


class ApiModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class CreateSessionRequest(ApiModel):
    mode: SessionMode
    title: str = Field(min_length=1, max_length=200)
    repository_path: str | None = Field(default=None, max_length=1024)
    base_commit: str | None = Field(default=None, max_length=128)
    allowed_paths: tuple[str, ...] = Field(default=(), max_length=1000)
    test_command: tuple[str, ...] = Field(default=(), max_length=64)
    provider_profile: str = Field(default="default", min_length=1, max_length=128)

    @model_validator(mode="after")
    def validate_mode_options(self) -> CreateSessionRequest:
        if self.mode is SessionMode.PROJECT and not self.repository_path:
            raise ValueError("project session requires repository_path")
        if self.mode is SessionMode.CHAT and (
            self.repository_path or self.base_commit or self.allowed_paths or self.test_command
        ):
            raise ValueError("chat session cannot include project options")
        return self


class StartSessionRequest(ApiModel):
    title: str = Field(min_length=1, max_length=200)
    repository_path: str | None = Field(default=None, max_length=1024)
    test_command: tuple[str, ...] = Field(
        default=("python", "-m", "pytest", "-q"),
        max_length=64,
    )
    initial_message: str = Field(min_length=1, max_length=200_000)
    provider_profile: str = Field(default="default", min_length=1, max_length=128)


class RenameSessionRequest(ApiModel):
    title: str = Field(min_length=1, max_length=200)
    expected_session_version: int = Field(gt=0)


class SendMessageRequest(ApiModel):
    content: str = Field(min_length=1, max_length=200_000)
    expected_session_version: int = Field(gt=0)


class ExpectedVersionRequest(ApiModel):
    expected_session_version: int = Field(gt=0)


class CancelTurnRequest(ApiModel):
    expected_turn_version: int = Field(gt=0)
    reason: str = Field(default="operator_cancelled", min_length=1, max_length=8000)


class ApprovalDecisionRequest(ApiModel):
    decision: ApprovalDecision
    expected_turn_version: int = Field(gt=0)
    reason: str = Field(min_length=1, max_length=8000)


class SessionResponse(ApiModel):
    id: UUID
    mode: SessionMode
    title: str
    repository_ref: str | None
    base_commit: str | None
    workspace_state: WorkspaceState | None
    status: SessionStatus
    active_turn_id: UUID | None
    session_context_artifact_id: UUID | None
    last_event_sequence: int
    version: int
    created_at: datetime
    updated_at: datetime


class TurnResponse(ApiModel):
    id: UUID
    session_id: UUID
    user_message_id: UUID
    status: TurnStatus
    base_commit: str | None
    result_commit: str | None
    current_step: int
    tool_call_count: int
    last_event_sequence: int
    budget: TurnBudget
    budget_usage: BudgetUsage
    pending_approval: dict[str, Any] | None
    outcome: dict[str, Any] | None
    failure_code: str | None
    version: int
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None


class MessageResponse(ApiModel):
    message_id: UUID
    session_id: UUID
    turn_id: UUID
    role: MessageRole
    content: str
    event_sequence: int
    created_at: datetime


class SessionDetailResponse(SessionResponse):
    latest_turn: TurnResponse | None
    messages: tuple[MessageResponse, ...]


class SendMessageResponse(ApiModel):
    session: SessionResponse
    turn: TurnResponse


class StartSessionResponse(ApiModel):
    session: SessionResponse
    turn: TurnResponse


class EventResponse(ApiModel):
    event_id: UUID
    session_id: UUID
    turn_id: UUID | None
    step_id: UUID | None
    sequence: int
    type: EventType
    schema_version: str
    created_at: datetime
    payload: dict[str, Any]
    causation_id: UUID | None
    correlation_id: UUID | None
    trace_id: UUID | None


class ToolProjectionResponse(ApiModel):
    tool_call_id: UUID | None
    provider_call_id: str | None
    tool_name: str | None
    tool_risk: str | None
    arguments_digest: str | None
    arguments_preview: dict[str, Any]
    policy_decision: str | None
    approval_status: str | None
    observation_event_id: UUID | None
    observation_status: str | None
    artifact_refs: tuple[UUID, ...]


class StepProjectionResponse(ApiModel):
    step_id: UUID
    step_index: int
    phase: StepPhase
    decision_type: str | None
    model_response_event_id: UUID | None
    model_output_artifact_id: UUID | None
    model_output_sha256: str | None
    tool: ToolProjectionResponse | None
    tools: tuple[ToolProjectionResponse, ...]
    failure_code: str | None
    progress_status: str
    no_progress_streak: int
    event_sequences: tuple[int, ...]


class ExecutionPlanResponse(ApiModel):
    turn_id: UUID
    turn_status: TurnStatus
    last_event_sequence: int
    current_step_id: UUID | None
    next_action: str
    completed_steps: int
    steps: tuple[StepProjectionResponse, ...]
    failure_code: str | None


class ArtifactResponse(ApiModel):
    artifact_id: UUID
    session_id: UUID
    turn_id: UUID | None
    kind: ArtifactKind
    media_type: str
    size_bytes: int
    sha256: str
    created_at: datetime


class AdmitMemoryRequest(ApiModel):
    namespace: str = Field(min_length=1, max_length=512)
    kind: MemoryKind
    content: str = Field(min_length=1, max_length=32_000)
    source_kind: MemorySourceKind
    source_event_ids: tuple[UUID, ...] = Field(min_length=1, max_length=100)


class MemoryResponse(ApiModel):
    memory_id: UUID
    namespace: str
    kind: MemoryKind
    status: MemoryStatus
    source_event_ids: tuple[UUID, ...]
    revision: int
    updated_at: datetime

    @classmethod
    def from_record(cls, record: MemoryRecord) -> MemoryResponse:
        return cls(
            memory_id=record.memory_id,
            namespace=record.namespace,
            kind=record.kind,
            status=record.status,
            source_event_ids=record.source_event_ids,
            revision=record.revision,
            updated_at=record.updated_at,
        )


class PickRepositoryResponse(ApiModel):
    repository_path: str | None
    cancelled: bool


class ErrorDetail(ApiModel):
    code: str
    message: str


class ErrorResponse(ApiModel):
    error: ErrorDetail
