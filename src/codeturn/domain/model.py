from decimal import Decimal
from enum import StrEnum

from pydantic import Field

from codeturn.domain.base import DomainModel


class PromptRole(StrEnum):
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"


class ModelMessage(DomainModel):
    role: PromptRole
    content: str = Field(min_length=1, max_length=200_000)
    name: str | None = Field(default=None, max_length=128)


class ModelRequest(DomainModel):
    messages: tuple[ModelMessage, ...] = Field(min_length=1, max_length=200)
    max_output_tokens: int = Field(gt=0)
    temperature: float | None = Field(default=None, ge=0, le=2)


class ModelResponse(DomainModel):
    content: str = Field(max_length=200_000)
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    cost_usd: Decimal | None = Field(default=None, ge=0)
    model: str | None = Field(default=None, max_length=256)
