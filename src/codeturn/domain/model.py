from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Any, Literal, cast

from pydantic import Field, model_validator

from codeturn.domain.base import DomainModel


class PromptRole(StrEnum):
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"


class TextBlock(DomainModel):
    type: Literal["text"] = "text"
    text: str = Field(min_length=1, max_length=200_000)


class ToolCallBlock(DomainModel):
    type: Literal["tool_call"] = "tool_call"
    provider_call_id: str = Field(min_length=1, max_length=256)
    tool_name: str = Field(min_length=1, max_length=128)
    arguments: dict[str, Any] = Field(default_factory=dict)


ResponseBlock = Annotated[TextBlock | ToolCallBlock, Field(discriminator="type")]


class ModelToolSpec(DomainModel):
    name: str = Field(min_length=1, max_length=128)
    description: str = Field(min_length=1, max_length=8000)
    parameters: dict[str, Any]


class ModelMessage(DomainModel):
    role: PromptRole
    content: str | None = Field(default=None, max_length=200_000)
    name: str | None = Field(default=None, max_length=128)
    tool_calls: tuple[ToolCallBlock, ...] = Field(default=(), max_length=64)
    tool_call_id: str | None = Field(default=None, max_length=256)

    @model_validator(mode="after")
    def validate_tool_protocol(self) -> ModelMessage:
        if self.role is PromptRole.TOOL:
            if self.tool_call_id is None:
                raise ValueError("tool messages require tool_call_id")
            if self.tool_calls:
                raise ValueError("tool messages cannot contain tool_calls")
            if not self.content:
                raise ValueError("tool messages require content")
        elif self.tool_call_id is not None:
            raise ValueError("only tool messages may set tool_call_id")
        if self.tool_calls and self.role is not PromptRole.ASSISTANT:
            raise ValueError("only assistant messages may contain tool_calls")
        if self.role in {PromptRole.SYSTEM, PromptRole.USER} and not self.content:
            raise ValueError(f"{self.role.value} messages require content")
        if self.role is PromptRole.ASSISTANT and not self.content and not self.tool_calls:
            raise ValueError("assistant messages require content or tool_calls")
        return self


class ModelRequest(DomainModel):
    messages: tuple[ModelMessage, ...] = Field(min_length=1, max_length=200)
    tools: tuple[ModelToolSpec, ...] = Field(default=(), max_length=64)
    max_output_tokens: int = Field(gt=0)
    temperature: float | None = Field(default=None, ge=0, le=2)


class ProviderCapabilities(DomainModel):
    context_window_tokens: int = Field(default=128_000, gt=0)
    max_output_tokens: int = Field(default=16_000, gt=0)
    safety_margin_tokens: int = Field(default=4_000, ge=0)

    @model_validator(mode="after")
    def validate_usable_context(self) -> ProviderCapabilities:
        if self.context_window_tokens <= self.max_output_tokens + self.safety_margin_tokens:
            raise ValueError("provider context window must leave usable input capacity")
        return self

    @property
    def usable_context_tokens(self) -> int:
        return (
            self.context_window_tokens
            - self.max_output_tokens
            - self.safety_margin_tokens
        )


class ModelResponse(DomainModel):
    blocks: tuple[ResponseBlock, ...] = Field(default=(), max_length=64)
    content: str | None = Field(default=None, max_length=200_000)
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    cost_usd: Decimal | None = Field(default=None, ge=0)
    model: str | None = Field(default=None, max_length=256)
    finish_reason: str | None = Field(default=None, max_length=64)
    primary_failure_kind: str | None = Field(default=None, max_length=64)
    primary_status_code: int | None = Field(default=None, ge=100, le=599)
    provider_payload: dict[str, Any] | None = None

    @model_validator(mode="before")
    @classmethod
    def populate_text_block(cls, value: Any) -> Any:
        if isinstance(value, dict):
            data = dict(cast(dict[str, Any], value))
            if not data.get("blocks") and data.get("content"):
                data["blocks"] = ({"type": "text", "text": data["content"]},)
            return data
        return value

    @model_validator(mode="after")
    def normalize_blocks(self) -> ModelResponse:
        blocks = self.blocks
        if not blocks:
            if not self.content:
                raise ValueError("model responses require content or tool calls")
            blocks = (TextBlock(text=self.content),)
        call_ids = [
            block.provider_call_id for block in blocks if isinstance(block, ToolCallBlock)
        ]
        if len(call_ids) != len(set(call_ids)):
            raise ValueError("provider_call_id values must be unique")
        return self

    @property
    def text(self) -> str:
        return "\n".join(block.text for block in self.blocks if isinstance(block, TextBlock))

    @property
    def tool_calls(self) -> tuple[ToolCallBlock, ...]:
        return tuple(block for block in self.blocks if isinstance(block, ToolCallBlock))
