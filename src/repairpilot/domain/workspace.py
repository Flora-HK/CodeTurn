from typing import Annotated
from uuid import UUID

from pydantic import Field

from repairpilot.domain.base import DomainModel, UtcDateTime
from repairpilot.domain.enums import WorkspaceKind, WorkspaceState
from repairpilot.domain.errors import InvalidTransition

PathValue = Annotated[str, Field(min_length=1, max_length=1_024)]


class WorkspaceSpec(DomainModel):
    repo_ref: str = Field(min_length=1, max_length=1_024)
    base_commit: str | None = Field(default=None, max_length=128)
    allowed_paths: tuple[PathValue, ...] = Field(default=(), max_length=1_000)


class WorkspaceRef(DomainModel):
    workspace_id: UUID
    kind: WorkspaceKind
    state: WorkspaceState
    base_commit: str | None = Field(default=None, max_length=128)
    created_at: UtcDateTime


WORKSPACE_TRANSITIONS: dict[WorkspaceState, frozenset[WorkspaceState]] = {
    WorkspaceState.CREATING: frozenset({WorkspaceState.READY}),
    WorkspaceState.READY: frozenset({WorkspaceState.STOPPING}),
    WorkspaceState.STOPPING: frozenset({WorkspaceState.DESTROYED, WorkspaceState.FAILED}),
    WorkspaceState.DESTROYED: frozenset(),
    WorkspaceState.FAILED: frozenset(),
}


def transition_workspace(
    workspace: WorkspaceRef,
    target: WorkspaceState,
) -> WorkspaceRef:
    if target not in WORKSPACE_TRANSITIONS[workspace.state]:
        raise InvalidTransition(f"workspace cannot transition from {workspace.state} to {target}")
    return workspace.model_copy(update={"state": target})
