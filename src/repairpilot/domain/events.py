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
from repairpilot.domain.errors import ErrorCode
from repairpilot.domain.run import RunSpec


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


AgentEvent = Annotated[
    RunCreatedEvent
    | RunStartedEvent
    | ModelRequestedEvent
    | ModelRespondedEvent
    | ActionParsedEvent
    | ActionRejectedEvent,
    Field(discriminator="type"),
]
EventAdapter = TypeAdapter(AgentEvent)
