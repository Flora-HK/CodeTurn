from datetime import UTC, datetime
from uuid import UUID

import pytest

from repairpilot.domain.checkpoint import Checkpoint, validate_checkpoint_for_resume
from repairpilot.domain.enums import TestStatus as CheckpointTestStatus
from repairpilot.domain.enums import WorkspaceKind, WorkspaceState
from repairpilot.domain.errors import CheckpointInvalid
from repairpilot.domain.workspace import WorkspaceRef

NOW = datetime(2026, 11, 27, 12, tzinfo=UTC)


def make_workspace() -> WorkspaceRef:
    return WorkspaceRef(
        workspace_id=UUID("00000000-0000-4000-8000-000000000040"),
        kind=WorkspaceKind.DOCKER,
        state=WorkspaceState.READY,
        base_commit="abc123",
        created_at=NOW,
    )


def make_checkpoint() -> Checkpoint:
    return Checkpoint(
        checkpoint_id=UUID("00000000-0000-4000-8000-000000000041"),
        run_id=UUID("00000000-0000-4000-8000-000000000042"),
        version=1,
        last_event_sequence=3,
        next_step=2,
        completed_tool_call_ids=(),
        workspace_ref=make_workspace(),
        last_test_status=CheckpointTestStatus.PASSED,
        created_at=NOW,
    )


def test_checkpoint_cannot_exceed_persisted_event_sequence() -> None:
    class RunView:
        id = UUID("00000000-0000-4000-8000-000000000042")
        workspace_ref = make_workspace()
        last_event_sequence = 3

    with pytest.raises(CheckpointInvalid):
        validate_checkpoint_for_resume(
            make_checkpoint(),
            RunView(),
            persisted_event_sequence=2,
        )


def test_valid_checkpoint_matches_run_and_workspace() -> None:
    class RunView:
        id = UUID("00000000-0000-4000-8000-000000000042")
        workspace_ref = make_workspace()
        last_event_sequence = 3

    validate_checkpoint_for_resume(
        make_checkpoint(),
        RunView(),
        persisted_event_sequence=3,
    )
