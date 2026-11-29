from datetime import datetime
from uuid import UUID

from pydantic import Field

from codeturn.domain.base import DomainModel
from codeturn.domain.turn import PendingApproval
from codeturn.domain.workspace import WorkspaceRef


class TurnCheckpoint(DomainModel):
    checkpoint_id: UUID
    session_id: UUID
    turn_id: UUID
    version: int = Field(gt=0)
    last_event_sequence: int = Field(gt=0)
    next_step: int = Field(ge=0)
    completed_tool_call_ids: tuple[UUID, ...] = Field(default=(), max_length=10_000)
    workspace_ref: WorkspaceRef | None = None
    context_summary_artifact_id: UUID | None = None
    pending_approval: PendingApproval | None = None
    created_at: datetime
