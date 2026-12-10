from datetime import UTC, datetime
from uuid import UUID

from codeturn.domain.checkpoint import TurnCheckpoint
from codeturn.domain.enums import EventType, TurnStatus
from codeturn.domain.event import SessionEvent
from codeturn.domain.recovery import (
    RecoveryAction,
    RecoveryClassification,
    assess_recovery,
)
from codeturn.domain.turn import AgentTurn, PendingApproval, TurnOutcome
from codeturn.domain.workspace import WorkspaceRef

NOW = datetime(2026, 12, 5, 10, tzinfo=UTC)
SESSION_ID = UUID(int=1)
TURN_ID = UUID(int=2)
STEP_ID = UUID(int=3)
TOOL_CALL_ID = UUID(int=4)
CHECKPOINT_ID = UUID(int=5)


def turn(status: TurnStatus = TurnStatus.RUNNING) -> AgentTurn:
    return AgentTurn(
        id=TURN_ID,
        session_id=SESSION_ID,
        user_message_id=UUID(int=6),
        status=status,
        created_at=NOW,
        updated_at=NOW,
        completed_at=(
            NOW
            if status in {TurnStatus.COMPLETED, TurnStatus.FAILED, TurnStatus.CANCELLED}
            else None
        ),
        failure_code=("FAILED_CODE" if status is TurnStatus.FAILED else None),
        outcome=(TurnOutcome(summary="completed") if status is TurnStatus.COMPLETED else None),
        pending_approval=(
            PendingApproval(
                approval_id=UUID(int=7),
                tool_call_id=TOOL_CALL_ID,
                tool_name="apply_patch",
                arguments_digest="a" * 64,
                reason="approval required",
                requested_at=NOW,
            )
            if status is TurnStatus.WAITING_APPROVAL
            else None
        ),
    )


def event(
    sequence: int,
    event_type: EventType,
    *,
    step_id: UUID | None = None,
    payload: dict | None = None,
) -> SessionEvent:
    return SessionEvent(
        event_id=UUID(int=100 + sequence),
        session_id=SESSION_ID,
        turn_id=TURN_ID,
        step_id=step_id,
        sequence=sequence,
        type=event_type,
        created_at=NOW,
        payload=payload or {},
    )


def checkpoint(sequence: int) -> TurnCheckpoint:
    return TurnCheckpoint(
        checkpoint_id=CHECKPOINT_ID,
        session_id=SESSION_ID,
        turn_id=TURN_ID,
        version=sequence,
        last_event_sequence=sequence,
        next_step=1,
        created_at=NOW,
    )


def saved_checkpoint(sequence: int) -> SessionEvent:
    return event(
        sequence,
        EventType.CHECKPOINT_SAVED,
        payload={"checkpoint_id": str(CHECKPOINT_ID)},
    )


def test_model_request_without_response_is_safely_retried_in_same_step() -> None:
    events = (
        event(1, EventType.TURN_STARTED),
        saved_checkpoint(2),
        event(
            3,
            EventType.MODEL_REQUESTED,
            step_id=STEP_ID,
            payload={"step_index": 1},
        ),
    )

    decision = assess_recovery(
        turn(),
        events,
        checkpoint(2),
        workspace_available=True,
    )

    assert decision.classification is RecoveryClassification.RETRY_MODEL_STEP
    assert decision.action is RecoveryAction.RETRY_MODEL
    assert decision.step_id == STEP_ID
    assert decision.step_index == 1


def test_tool_started_without_terminal_evidence_is_uncertain() -> None:
    events = (
        event(1, EventType.TURN_STARTED),
        saved_checkpoint(2),
        event(3, EventType.TOOL_STARTED, payload={"tool_call_id": str(TOOL_CALL_ID)}),
    )

    decision = assess_recovery(
        turn(),
        events,
        checkpoint(2),
        workspace_available=True,
    )

    assert decision.classification is RecoveryClassification.TOOL_RESULT_UNCERTAIN
    assert decision.tool_call_id == TOOL_CALL_ID


def test_checkpoint_ahead_of_events_is_invalid() -> None:
    events = (
        event(1, EventType.TURN_STARTED),
        saved_checkpoint(2),
    )

    decision = assess_recovery(
        turn(),
        events,
        checkpoint(99),
        workspace_available=True,
    )

    assert decision.classification is RecoveryClassification.CHECKPOINT_INVALID


def test_checkpoint_from_another_turn_is_invalid() -> None:
    events = (
        event(1, EventType.TURN_STARTED),
        saved_checkpoint(2),
    )
    foreign = checkpoint(2).model_copy(update={"turn_id": UUID(int=99)})

    decision = assess_recovery(
        turn(),
        events,
        foreign,
        workspace_available=True,
    )

    assert decision.classification is RecoveryClassification.CHECKPOINT_INVALID


def test_checkpoint_workspace_mismatch_is_invalid() -> None:
    events = (
        event(1, EventType.TURN_STARTED),
        saved_checkpoint(2),
    )
    workspace_checkpoint = checkpoint(2).model_copy(
        update={
            "workspace_ref": WorkspaceRef(
                workspace_id=UUID(int=8),
                base_commit="a" * 40,
                created_at=NOW,
            )
        }
    )

    decision = assess_recovery(
        turn(),
        events,
        workspace_checkpoint,
        workspace_available=True,
        workspace_id=UUID(int=9),
        workspace_base_commit="a" * 40,
    )

    assert decision.classification is RecoveryClassification.CHECKPOINT_INVALID


def test_checkpoint_completed_tool_without_evidence_is_invalid() -> None:
    events = (
        event(1, EventType.TURN_STARTED),
        saved_checkpoint(2),
    )
    incomplete = checkpoint(2).model_copy(
        update={"completed_tool_call_ids": (UUID(int=88),)}
    )

    decision = assess_recovery(
        turn(),
        events,
        incomplete,
        workspace_available=True,
    )

    assert decision.classification is RecoveryClassification.CHECKPOINT_INVALID


def test_missing_workspace_is_reported_before_resume() -> None:
    decision = assess_recovery(
        turn(),
        (event(1, EventType.TURN_STARTED),),
        None,
        workspace_available=False,
    )

    assert decision.classification is RecoveryClassification.WORKSPACE_UNAVAILABLE


def test_observed_tool_can_continue_without_replaying_it() -> None:
    events = (
        event(1, EventType.TURN_STARTED),
        saved_checkpoint(2),
        event(3, EventType.TOOL_STARTED, payload={"tool_call_id": str(TOOL_CALL_ID)}),
        event(4, EventType.TOOL_FINISHED, payload={"tool_call_id": str(TOOL_CALL_ID)}),
        event(5, EventType.OBSERVATION_RECORDED, payload={"tool_call_id": str(TOOL_CALL_ID)}),
    )

    decision = assess_recovery(
        turn(),
        events,
        checkpoint(2),
        workspace_available=True,
    )

    assert decision.classification is RecoveryClassification.SAFE_TO_CONTINUE
    assert decision.action is RecoveryAction.CONTINUE


def test_tool_terminal_event_without_observation_is_uncertain() -> None:
    for terminal_type in (EventType.TOOL_FINISHED, EventType.TOOL_FAILED):
        events = (
            event(1, EventType.TURN_STARTED),
            saved_checkpoint(2),
            event(
                3,
                EventType.TOOL_STARTED,
                payload={"tool_call_id": str(TOOL_CALL_ID)},
            ),
            event(4, terminal_type, payload={"tool_call_id": str(TOOL_CALL_ID)}),
        )

        decision = assess_recovery(
            turn(),
            events,
            checkpoint(2),
            workspace_available=True,
        )

        assert decision.classification is RecoveryClassification.TOOL_RESULT_UNCERTAIN
        assert decision.tool_call_id == TOOL_CALL_ID


def test_checkpoint_completed_tool_requires_observation() -> None:
    events = (
        event(1, EventType.TURN_STARTED),
        saved_checkpoint(2),
        event(3, EventType.TOOL_STARTED, payload={"tool_call_id": str(TOOL_CALL_ID)}),
        event(4, EventType.TOOL_FINISHED, payload={"tool_call_id": str(TOOL_CALL_ID)}),
    )
    observed_checkpoint = checkpoint(2).model_copy(
        update={"completed_tool_call_ids": (TOOL_CALL_ID,)}
    )

    decision = assess_recovery(
        turn(),
        events,
        observed_checkpoint,
        workspace_available=True,
    )

    assert decision.classification is RecoveryClassification.TOOL_RESULT_UNCERTAIN
    assert decision.tool_call_id == TOOL_CALL_ID


def test_model_response_with_artifact_can_replay_without_decision() -> None:
    events = (
        event(1, EventType.TURN_STARTED),
        saved_checkpoint(2),
        event(3, EventType.MODEL_REQUESTED, step_id=STEP_ID),
        event(
            4,
            EventType.MODEL_RESPONDED,
            step_id=STEP_ID,
            payload={
                "model_output_artifact_id": str(UUID(int=20)),
                "model_output_sha256": "a" * 64,
            },
        ),
    )

    decision = assess_recovery(
        turn(),
        events,
        checkpoint(2),
        workspace_available=True,
    )

    assert decision.classification is RecoveryClassification.SAFE_TO_CONTINUE
    assert decision.action is RecoveryAction.REPLAY_MODEL_OUTPUT
    assert decision.step_id == STEP_ID


def test_model_response_without_artifact_cannot_replay() -> None:
    events = (
        event(1, EventType.TURN_STARTED),
        saved_checkpoint(2),
        event(3, EventType.MODEL_REQUESTED, step_id=STEP_ID),
        event(4, EventType.MODEL_RESPONDED, step_id=STEP_ID),
    )

    decision = assess_recovery(
        turn(),
        events,
        checkpoint(2),
        workspace_available=True,
    )

    assert decision.classification is RecoveryClassification.CHECKPOINT_INVALID


def test_waiting_approval_is_not_resumed_without_an_approval_decision() -> None:
    decision = assess_recovery(
        turn(TurnStatus.WAITING_APPROVAL),
        (event(1, EventType.TURN_STARTED),),
        None,
        workspace_available=True,
    )

    assert decision.classification is RecoveryClassification.WAIT_FOR_APPROVAL


def test_terminal_turn_is_never_resumed() -> None:
    decision = assess_recovery(
        turn(TurnStatus.COMPLETED),
        (event(1, EventType.TURN_COMPLETED),),
        None,
        workspace_available=True,
    )

    assert decision.classification is RecoveryClassification.TERMINAL
