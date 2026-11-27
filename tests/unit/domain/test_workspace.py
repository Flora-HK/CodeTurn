from datetime import UTC, datetime
from uuid import UUID

import pytest

from repairpilot.domain.enums import WorkspaceKind, WorkspaceState
from repairpilot.domain.errors import InvalidTransition
from repairpilot.domain.workspace import WorkspaceRef, transition_workspace


def make_workspace(state: WorkspaceState = WorkspaceState.CREATING) -> WorkspaceRef:
    return WorkspaceRef(
        workspace_id=UUID("00000000-0000-4000-8000-000000000001"),
        kind=WorkspaceKind.DOCKER,
        state=state,
        base_commit="abc123",
        created_at=datetime(2026, 11, 27, tzinfo=UTC),
    )


def test_workspace_follows_declared_lifecycle() -> None:
    ready = transition_workspace(make_workspace(), WorkspaceState.READY)
    stopping = transition_workspace(ready, WorkspaceState.STOPPING)
    destroyed = transition_workspace(stopping, WorkspaceState.DESTROYED)
    assert destroyed.state is WorkspaceState.DESTROYED


def test_destroyed_workspace_cannot_become_ready() -> None:
    workspace = make_workspace(WorkspaceState.DESTROYED)
    with pytest.raises(InvalidTransition):
        transition_workspace(workspace, WorkspaceState.READY)
