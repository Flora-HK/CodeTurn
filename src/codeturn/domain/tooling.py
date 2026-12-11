import hashlib
import json
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import Field

from codeturn.domain.base import DomainModel
from codeturn.domain.enums import PolicyDecision, ToolCallStatus, ToolRisk
from codeturn.domain.errors import ErrorCode
from codeturn.domain.workspace import WorkspaceRef


class ToolExecutionScope(DomainModel):
    session_id: UUID
    turn_id: UUID
    tool_call_id: UUID
    workspace_ref: WorkspaceRef | None = None
    allowed_paths: tuple[str, ...] = ()
    test_command: tuple[str, ...] = ()


class Observation(DomainModel):
    status: ToolCallStatus
    summary: str = Field(min_length=1, max_length=8000)
    structured_data: dict[str, Any] = Field(default_factory=dict)
    model_view_schema: Literal["tool-view-v1"] = "tool-view-v1"
    model_view: dict[str, Any] = Field(default_factory=dict)
    artifact_refs: tuple[UUID, ...] = Field(default=(), max_length=256)
    truncated: bool = False
    duration_ms: int = Field(default=0, ge=0)
    error_code: ErrorCode | None = None
    made_progress: bool = False


class PreparedToolCall(DomainModel):
    tool_name: str
    decision: PolicyDecision
    risk: ToolRisk
    arguments_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    arguments: dict[str, Any] = Field(default_factory=dict)
    arguments_preview: dict[str, Any] = Field(default_factory=dict)
    reason: str = Field(min_length=1, max_length=8000)
    error_code: ErrorCode | None = None


class ToolEvidence(DomainModel):
    tool_call_id: UUID
    provider_call_id: str | None = None
    step_id: UUID | None = None
    tool_name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    arguments_digest: str
    observation: Observation
    recorded_at: datetime


class CommandResult(DomainModel):
    exit_code: int
    timed_out: bool
    duration_ms: int = Field(ge=0)
    stdout_summary: str = Field(default="", max_length=8000)
    stderr_summary: str = Field(default="", max_length=8000)
    truncated: bool = False
    stdout_artifact_id: UUID | None = None
    stderr_artifact_id: UUID | None = None


def arguments_digest(arguments: dict[str, Any]) -> str:
    canonical = json.dumps(
        arguments,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()
