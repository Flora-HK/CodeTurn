from typing import Protocol
from uuid import UUID

from pydantic import Field

from repairpilot.domain.base import CheckpointSchemaVersion, DomainModel, UtcDateTime
from repairpilot.domain.enums import TestStatus
from repairpilot.domain.errors import CheckpointInvalid
from repairpilot.domain.workspace import WorkspaceRef


class Checkpoint(DomainModel):
    checkpoint_id: UUID
    run_id: UUID
    checkpoint_version: CheckpointSchemaVersion = "checkpoint-v1"
    version: int = Field(gt=0)
    last_event_sequence: int = Field(gt=0)
    next_step: int = Field(ge=0)
    completed_tool_call_ids: tuple[UUID, ...] = Field(default=(), max_length=10_000)
    workspace_ref: WorkspaceRef
    context_summary_artifact_id: UUID | None = None
    last_test_status: TestStatus = TestStatus.UNKNOWN
    created_at: UtcDateTime


class RunCheckpointView(Protocol):
    @property
    def id(self) -> UUID: ...

    @property
    def workspace_ref(self) -> WorkspaceRef: ...

    @property
    def last_event_sequence(self) -> int: ...


def validate_checkpoint_for_resume(
    checkpoint: Checkpoint,
    run: RunCheckpointView,
    *,
    persisted_event_sequence: int,
) -> None:
    if checkpoint.run_id != run.id:
        raise CheckpointInvalid("checkpoint belongs to a different run")
    if checkpoint.last_event_sequence > persisted_event_sequence:
        raise CheckpointInvalid("checkpoint references an uncommitted event")
    if checkpoint.last_event_sequence > run.last_event_sequence:
        raise CheckpointInvalid("checkpoint is ahead of run projection")
    if checkpoint.workspace_ref != run.workspace_ref:
        raise CheckpointInvalid("checkpoint workspace does not match run")
