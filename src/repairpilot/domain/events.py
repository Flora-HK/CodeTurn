from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, TypeAdapter

from repairpilot.domain.actions import AgentAction
from repairpilot.domain.base import (
    AgentProtocolVersion,
    DomainModel,
    UtcDateTime,
)
from repairpilot.domain.budgets import RunBudget
from repairpilot.domain.enums import AcceptanceKind, PolicyDecision, TestStatus
from repairpilot.domain.errors import ErrorCode
from repairpilot.domain.run import RunSpec
from repairpilot.domain.tooling import (
    ApprovalArgumentsPreview,
    ArgumentsDigest,
    Observation,
)


class EventBase(DomainModel):
    event_id: UUID
    run_id: UUID
    sequence: int = Field(ge=1)
    schema_version: AgentProtocolVersion = "agent-protocol-v1"
    created_at: UtcDateTime
    causation_id: UUID | None = None
    correlation_id: UUID | None = None


class EmptyPayload(DomainModel):
    pass


class RunCreatedPayload(DomainModel):
    spec: RunSpec
    budget: RunBudget


class ModelRequestedPayload(DomainModel):
    step: int = Field(ge=0)
    provider: str = Field(min_length=1, max_length=128)
    model: str = Field(min_length=1, max_length=128)
    request_artifact_id: UUID | None = None


class ModelRespondedPayload(DomainModel):
    step: int = Field(ge=0)
    response_artifact_id: UUID | None = None
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    cost_usd: Decimal | None = Field(default=None, ge=0)


class ActionParsedPayload(DomainModel):
    step: int = Field(ge=0)
    action: AgentAction


class ActionRejectedPayload(DomainModel):
    step: int = Field(ge=0)
    error_code: ErrorCode
    message: str = Field(min_length=1, max_length=8_000)


class RunCreatedEvent(EventBase):
    type: Literal["RUN_CREATED"] = "RUN_CREATED"
    payload: RunCreatedPayload


class RunStartedEvent(EventBase):
    type: Literal["RUN_STARTED"] = "RUN_STARTED"
    payload: EmptyPayload = EmptyPayload()


class ModelRequestedEvent(EventBase):
    type: Literal["MODEL_REQUESTED"] = "MODEL_REQUESTED"
    payload: ModelRequestedPayload


class ModelRespondedEvent(EventBase):
    type: Literal["MODEL_RESPONDED"] = "MODEL_RESPONDED"
    payload: ModelRespondedPayload


class ActionParsedEvent(EventBase):
    type: Literal["ACTION_PARSED"] = "ACTION_PARSED"
    payload: ActionParsedPayload


class ActionRejectedEvent(EventBase):
    type: Literal["ACTION_REJECTED"] = "ACTION_REJECTED"
    payload: ActionRejectedPayload


class PolicyDecidedPayload(DomainModel):
    tool_call_id: UUID
    tool_name: str = Field(min_length=1, max_length=128)
    decision: PolicyDecision
    reason_code: str = Field(min_length=1, max_length=128)


class ApprovalRequestedPayload(DomainModel):
    approval_request_id: UUID | None = None
    tool_call_id: UUID
    tool_name: str = Field(min_length=1, max_length=128)
    arguments_digest: ArgumentsDigest
    arguments_preview: ApprovalArgumentsPreview | None = None
    reason: str = Field(min_length=1, max_length=8_000)


class ApprovalGrantedPayload(DomainModel):
    tool_call_id: UUID
    decision_reason: str = Field(min_length=1, max_length=8_000)


class ApprovalDeniedPayload(DomainModel):
    tool_call_id: UUID
    decision_reason: str = Field(min_length=1, max_length=8_000)


class ToolStartedPayload(DomainModel):
    tool_call_id: UUID
    tool_name: str = Field(min_length=1, max_length=128)
    arguments_digest: ArgumentsDigest


class ToolFinishedPayload(DomainModel):
    tool_call_id: UUID
    tool_name: str = Field(min_length=1, max_length=128)
    observation: Observation
    duration_ms: int = Field(ge=0)


class ToolFailedPayload(DomainModel):
    tool_call_id: UUID
    tool_name: str = Field(min_length=1, max_length=128)
    error_code: ErrorCode
    duration_ms: int = Field(ge=0)


class ObservationRecordedPayload(DomainModel):
    tool_call_id: UUID
    observation: Observation


class ContextCompactionStartedPayload(DomainModel):
    step: int = Field(ge=0)
    reason: str = Field(min_length=1, max_length=8_000)
    estimated_input_tokens: int = Field(ge=0)


class ContextCompactedPayload(DomainModel):
    step: int = Field(ge=0)
    summary_artifact_id: UUID
    input_tokens_after: int = Field(ge=0)


class CheckpointSavedPayload(DomainModel):
    checkpoint_id: UUID
    checkpoint_version: Literal["checkpoint-v1"] = "checkpoint-v1"
    last_event_sequence: int = Field(ge=1)


class RunResumedPayload(DomainModel):
    checkpoint_id: UUID
    previous_sequence: int = Field(ge=0)


class RunCompletedPayload(DomainModel):
    summary: str = Field(min_length=1, max_length=8_000)
    acceptance_kind: AcceptanceKind
    test_status: TestStatus
    patch_artifact_id: UUID | None = None


class RunFailedPayload(DomainModel):
    error_code: ErrorCode
    summary: str = Field(min_length=1, max_length=8_000)


class RunCancelledPayload(DomainModel):
    reason: str = Field(min_length=1, max_length=8_000)
    cancelled_by: str = Field(min_length=1, max_length=128)


class PolicyDecidedEvent(EventBase):
    type: Literal["POLICY_DECIDED"] = "POLICY_DECIDED"
    payload: PolicyDecidedPayload


class ApprovalRequestedEvent(EventBase):
    type: Literal["APPROVAL_REQUESTED"] = "APPROVAL_REQUESTED"
    payload: ApprovalRequestedPayload


class ApprovalGrantedEvent(EventBase):
    type: Literal["APPROVAL_GRANTED"] = "APPROVAL_GRANTED"
    payload: ApprovalGrantedPayload


class ApprovalDeniedEvent(EventBase):
    type: Literal["APPROVAL_DENIED"] = "APPROVAL_DENIED"
    payload: ApprovalDeniedPayload


class ToolStartedEvent(EventBase):
    type: Literal["TOOL_STARTED"] = "TOOL_STARTED"
    payload: ToolStartedPayload


class ToolFinishedEvent(EventBase):
    type: Literal["TOOL_FINISHED"] = "TOOL_FINISHED"
    payload: ToolFinishedPayload


class ToolFailedEvent(EventBase):
    type: Literal["TOOL_FAILED"] = "TOOL_FAILED"
    payload: ToolFailedPayload


class ObservationRecordedEvent(EventBase):
    type: Literal["OBSERVATION_RECORDED"] = "OBSERVATION_RECORDED"
    payload: ObservationRecordedPayload


class ContextCompactionStartedEvent(EventBase):
    type: Literal["CONTEXT_COMPACTION_STARTED"] = "CONTEXT_COMPACTION_STARTED"
    payload: ContextCompactionStartedPayload


class ContextCompactedEvent(EventBase):
    type: Literal["CONTEXT_COMPACTED"] = "CONTEXT_COMPACTED"
    payload: ContextCompactedPayload


class CheckpointSavedEvent(EventBase):
    type: Literal["CHECKPOINT_SAVED"] = "CHECKPOINT_SAVED"
    payload: CheckpointSavedPayload


class RunResumedEvent(EventBase):
    type: Literal["RUN_RESUMED"] = "RUN_RESUMED"
    payload: RunResumedPayload


class RunCompletedEvent(EventBase):
    type: Literal["RUN_COMPLETED"] = "RUN_COMPLETED"
    payload: RunCompletedPayload


class RunFailedEvent(EventBase):
    type: Literal["RUN_FAILED"] = "RUN_FAILED"
    payload: RunFailedPayload


class RunCancelledEvent(EventBase):
    type: Literal["RUN_CANCELLED"] = "RUN_CANCELLED"
    payload: RunCancelledPayload


AgentEvent = Annotated[
    RunCreatedEvent
    | RunStartedEvent
    | ModelRequestedEvent
    | ModelRespondedEvent
    | ActionParsedEvent
    | ActionRejectedEvent
    | PolicyDecidedEvent
    | ApprovalRequestedEvent
    | ApprovalGrantedEvent
    | ApprovalDeniedEvent
    | ToolStartedEvent
    | ToolFinishedEvent
    | ToolFailedEvent
    | ObservationRecordedEvent
    | ContextCompactionStartedEvent
    | ContextCompactedEvent
    | CheckpointSavedEvent
    | RunResumedEvent
    | RunCompletedEvent
    | RunFailedEvent
    | RunCancelledEvent,
    Field(discriminator="type"),
]
EventAdapter = TypeAdapter(AgentEvent)
