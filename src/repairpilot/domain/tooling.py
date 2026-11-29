import hashlib
import json
from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, Field, JsonValue, model_validator

from repairpilot.domain.base import BoundedJsonObject, DomainModel, UtcDateTime
from repairpilot.domain.enums import ToolCallStatus
from repairpilot.domain.errors import ErrorCode

ArgumentsDigest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
MAX_APPROVAL_PREVIEW_BYTES = 8 * 1024


def validate_approval_preview(value: dict[str, JsonValue]) -> dict[str, JsonValue]:
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    if len(encoded) > MAX_APPROVAL_PREVIEW_BYTES:
        raise ValueError(f"approval argument preview exceeds {MAX_APPROVAL_PREVIEW_BYTES} bytes")
    return dict(value)


ApprovalArgumentsPreview = Annotated[
    BoundedJsonObject,
    AfterValidator(validate_approval_preview),
]


def arguments_digest(arguments: dict[str, JsonValue]) -> str:
    canonical = json.dumps(
        arguments,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


class Observation(DomainModel):
    status: ToolCallStatus
    summary: str = Field(min_length=1, max_length=8_000)
    structured_data: BoundedJsonObject = Field(default_factory=dict)
    artifact_refs: tuple[UUID, ...] = Field(default=(), max_length=256)
    truncated: bool = False
    error_code: ErrorCode | None = None
    duration_ms: int = Field(default=0, ge=0)


class ToolCall(DomainModel):
    tool_call_id: UUID
    tool_name: str = Field(min_length=1, max_length=128)
    arguments_digest: ArgumentsDigest
    status: ToolCallStatus
    started_at: UtcDateTime | None = None
    finished_at: UtcDateTime | None = None
    error_code: ErrorCode | None = None
    artifact_ids: tuple[UUID, ...] = Field(default=(), max_length=256)

    @model_validator(mode="after")
    def validate_time_order(self) -> ToolCall:
        if (
            self.started_at is not None
            and self.finished_at is not None
            and self.finished_at < self.started_at
        ):
            raise ValueError("finished_at cannot precede started_at")
        return self


class CommandResult(DomainModel):
    exit_code: int
    timed_out: bool
    duration_ms: int = Field(ge=0)
    stdout_summary: str = Field(default="", max_length=8_000)
    stderr_summary: str = Field(default="", max_length=8_000)
    truncated: bool = False
    stdout_artifact_id: UUID | None = None
    stderr_artifact_id: UUID | None = None
