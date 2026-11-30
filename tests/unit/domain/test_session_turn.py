from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest

from codeturn.domain.enums import SessionStatus, TestStatus, TurnStatus
from codeturn.domain.errors import InvalidTransition
from codeturn.domain.session import (
    AgentSession,
    create_chat_session,
    create_project_session,
    create_workspace_session,
    transition_session,
)
from codeturn.domain.turn import (
    AgentTurn,
    TurnOutcome,
    new_turn,
    transition_turn,
)
from codeturn.domain.workspace import WorkspaceRef

NOW = datetime(2026, 11, 29, 12, tzinfo=UTC)
SESSION_ID = UUID("10000000-0000-4000-8000-000000000001")
TURN_ID = UUID("20000000-0000-4000-8000-000000000001")
MESSAGE_ID = UUID("30000000-0000-4000-8000-000000000001")
WORKSPACE_ID = UUID("40000000-0000-4000-8000-000000000001")


def workspace() -> WorkspaceRef:
    return WorkspaceRef(
        workspace_id=WORKSPACE_ID,
        base_commit="a" * 40,
        created_at=NOW,
    )


def test_chat_session_has_no_repository_or_workspace() -> None:
    session = create_chat_session(
        session_id=SESSION_ID,
        title="Explain Python protocols",
        created_at=NOW,
    )

    assert session.mode.value == "CHAT"
    assert session.repository_ref is None
    assert session.workspace_ref is None
    assert session.active_turn_id is None


def test_project_session_requires_repository_and_workspace() -> None:
    with pytest.raises(ValueError):
        AgentSession(
            id=SESSION_ID,
            mode="PROJECT",
            title="Repository analysis",
            repository_ref=None,
            base_commit=None,
            workspace_ref=None,
            status=SessionStatus.ACTIVE,
            active_turn_id=None,
            session_context_artifact_id=None,
            version=1,
            created_at=NOW,
            updated_at=NOW,
        )

    session = create_project_session(
        session_id=SESSION_ID,
        title="Repository analysis",
        repository_ref="demo-repository",
        base_commit="a" * 40,
        workspace_ref=workspace(),
        test_command=("python", "-m", "pytest", "-q"),
        created_at=NOW,
    )
    assert session.mode.value == "PROJECT"
    assert session.workspace_ref == workspace()


def test_workspace_session_can_start_without_repository() -> None:
    session = create_workspace_session(
        session_id=SESSION_ID,
        title="Start from a blank workspace",
        repository_ref=None,
        base_commit="a" * 40,
        workspace_ref=workspace(),
        test_command=("python", "-m", "pytest", "-q"),
        created_at=NOW,
    )

    assert session.mode.value == "PROJECT"
    assert session.repository_ref is None
    assert session.workspace_ref == workspace()
    assert session.capability.value == "EDIT"


def test_session_archive_and_unarchive_round_trip() -> None:
    session = create_chat_session(
        session_id=SESSION_ID,
        title="Archive me",
        created_at=NOW,
    )
    archived = transition_session(
        session,
        SessionStatus.ARCHIVED,
        at=NOW + timedelta(seconds=1),
        expected_version=1,
    )
    restored = transition_session(
        archived,
        SessionStatus.ACTIVE,
        at=NOW + timedelta(seconds=2),
        expected_version=2,
    )

    assert archived.status is SessionStatus.ARCHIVED
    assert restored.status is SessionStatus.ACTIVE
    assert restored.version == 3


def test_turn_legal_and_terminal_transitions() -> None:
    queued = new_turn(
        turn_id=TURN_ID,
        session_id=SESSION_ID,
        user_message_id=MESSAGE_ID,
        created_at=NOW,
    )
    running = transition_turn(
        queued,
        TurnStatus.RUNNING,
        at=NOW,
        expected_version=queued.version,
    )
    completed = transition_turn(
        running,
        TurnStatus.COMPLETED,
        at=NOW + timedelta(seconds=1),
        expected_version=running.version,
        outcome=TurnOutcome(summary="answered", test_status=TestStatus.UNKNOWN),
    )

    assert completed.status is TurnStatus.COMPLETED
    assert completed.completed_at == NOW + timedelta(seconds=1)
    with pytest.raises(InvalidTransition):
        transition_turn(
            completed,
            TurnStatus.RUNNING,
            at=NOW + timedelta(seconds=2),
            expected_version=completed.version,
        )


def test_turn_stale_version_is_rejected() -> None:
    queued = new_turn(
        turn_id=TURN_ID,
        session_id=SESSION_ID,
        user_message_id=MESSAGE_ID,
        created_at=NOW,
    )
    with pytest.raises(InvalidTransition):
        transition_turn(
            queued,
            TurnStatus.RUNNING,
            at=NOW,
            expected_version=2,
        )


def test_failed_turn_requires_stable_failure_code() -> None:
    queued = new_turn(
        turn_id=TURN_ID,
        session_id=SESSION_ID,
        user_message_id=MESSAGE_ID,
        created_at=NOW,
    )
    running = transition_turn(
        queued,
        TurnStatus.RUNNING,
        at=NOW,
        expected_version=1,
    )
    with pytest.raises(InvalidTransition):
        transition_turn(
            running,
            TurnStatus.FAILED,
            at=NOW,
            expected_version=running.version,
        )

    failed = running.transition(
        TurnStatus.FAILED,
        at=NOW,
        expected_version=running.version,
        failure_code="MODEL_ERROR",
    )
    assert isinstance(failed, AgentTurn)
    assert failed.failure_code == "MODEL_ERROR"
