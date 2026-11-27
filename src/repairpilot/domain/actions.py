from typing import Annotated, Literal

from pydantic import Field, TypeAdapter

from repairpilot.domain.base import AgentProtocolVersion, BoundedJsonObject, DomainModel


class ToolCallAction(DomainModel):
    type: Literal["TOOL_CALL"] = "TOOL_CALL"
    schema_version: AgentProtocolVersion = "agent-protocol-v1"
    tool_name: str = Field(min_length=1, max_length=128)
    arguments: BoundedJsonObject
    reason: str = Field(min_length=1, max_length=8_000)


class RequestApprovalAction(DomainModel):
    type: Literal["REQUEST_APPROVAL"] = "REQUEST_APPROVAL"
    schema_version: AgentProtocolVersion = "agent-protocol-v1"
    tool_name: str = Field(min_length=1, max_length=128)
    arguments: BoundedJsonObject
    reason: str = Field(min_length=1, max_length=8_000)


class FinishAction(DomainModel):
    type: Literal["FINISH"] = "FINISH"
    schema_version: AgentProtocolVersion = "agent-protocol-v1"
    summary: str = Field(min_length=1, max_length=8_000)
    expected_status: Literal["COMPLETED"] = "COMPLETED"


AgentAction = Annotated[
    ToolCallAction | RequestApprovalAction | FinishAction,
    Field(discriminator="type"),
]
ActionAdapter = TypeAdapter(AgentAction)
