from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from codeturn.domain.budgets import BudgetUsage, TurnBudget
from codeturn.domain.enums import (
    ArtifactKind,
    EventType,
    MessageRole,
    SessionMode,
    SessionStatus,
    TurnStatus,
    WorkspaceState,
)


class ApiModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class CreateSessionRequest(ApiModel):
    mode: SessionMode
    title: str = Field(min_length=1, max_length=200)


class SendMessageRequest(ApiModel):
    content: str = Field(min_length=1, max_length=200_000)
    expected_session_version: int = Field(gt=0)


class ExpectedVersionRequest(ApiModel):
    expected_session_version: int = Field(gt=0)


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


class ArtifactResponse(ApiModel):
    artifact_id: UUID
    session_id: UUID
    turn_id: UUID | None
    kind: ArtifactKind
    media_type: str
    size_bytes: int
    sha256: str
    created_at: datetime


class ErrorDetail(ApiModel):
    code: str
    message: str


class ErrorResponse(ApiModel):
    error: ErrorDetail
