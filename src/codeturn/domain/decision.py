from typing import Annotated, Literal

from pydantic import Field, TypeAdapter

from codeturn.domain.base import DomainModel


class RespondDecision(DomainModel):
    type: Literal["RESPOND"] = "RESPOND"
    schema_version: Literal["codeturn-v1"] = "codeturn-v1"
    content: str = Field(min_length=1, max_length=200_000)


class CallToolDecision(DomainModel):
    type: Literal["CALL_TOOL"] = "CALL_TOOL"
    schema_version: Literal["codeturn-v1"] = "codeturn-v1"
    tool_name: str = Field(min_length=1, max_length=128)
    arguments: dict[str, object]
    reason: str = Field(min_length=1, max_length=8000)
    provider_call_id: str | None = Field(default=None, max_length=256)


ModelDecision = Annotated[RespondDecision | CallToolDecision, Field(discriminator="type")]
_DECISION_ADAPTER = TypeAdapter(ModelDecision)


def parse_decision(content: str) -> RespondDecision | CallToolDecision:
    return _DECISION_ADAPTER.validate_json(content)
