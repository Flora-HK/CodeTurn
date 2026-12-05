from collections.abc import Sequence
from enum import StrEnum
from uuid import UUID

from codeturn.domain.base import DomainModel
from codeturn.domain.checkpoint import TurnCheckpoint
from codeturn.domain.enums import EventType, TurnStatus
from codeturn.domain.event import SessionEvent
from codeturn.domain.turn import TERMINAL_TURN_STATUSES, AgentTurn


class RecoveryClassification(StrEnum):
    SAFE_TO_CONTINUE = "SAFE_TO_CONTINUE"
    RETRY_MODEL_STEP = "RETRY_MODEL_STEP"
    TOOL_RESULT_UNCERTAIN = "TOOL_RESULT_UNCERTAIN"
    CHECKPOINT_INVALID = "CHECKPOINT_INVALID"
    WORKSPACE_UNAVAILABLE = "WORKSPACE_UNAVAILABLE"
    WAIT_FOR_APPROVAL = "WAIT_FOR_APPROVAL"
    TERMINAL = "TERMINAL"


class RecoveryAction(StrEnum):
    CONTINUE = "CONTINUE"
    RETRY_MODEL = "RETRY_MODEL"
    REPLAY_MODEL_OUTPUT = "REPLAY_MODEL_OUTPUT"
    WAIT_APPROVAL = "WAIT_APPROVAL"
    STOP = "STOP"
    NONE = "NONE"


class RecoveryAssessment(DomainModel):
    classification: RecoveryClassification
    action: RecoveryAction
    step_id: UUID | None = None
    step_index: int | None = None
    tool_call_id: UUID | None = None
    checkpoint_id: UUID | None = None
    model_output_artifact_id: UUID | None = None
    model_output_sha256: str | None = None


def assess_recovery(
    turn: AgentTurn,
    events: Sequence[SessionEvent],
    checkpoint: TurnCheckpoint | None,
    *,
    workspace_available: bool,
    workspace_id: UUID | None = None,
    workspace_base_commit: str | None = None,
) -> RecoveryAssessment:
    turn_events = sorted(
        (event for event in events if event.turn_id == turn.id),
        key=lambda event: event.sequence,
    )
    if turn.status in TERMINAL_TURN_STATUSES:
        return RecoveryAssessment(
            classification=RecoveryClassification.TERMINAL,
            action=RecoveryAction.NONE,
        )
    if not workspace_available:
        return RecoveryAssessment(
            classification=RecoveryClassification.WORKSPACE_UNAVAILABLE,
            action=RecoveryAction.STOP,
        )

    uncertain_tool_call_id = _uncertain_tool_call(turn_events)
    if uncertain_tool_call_id is not None:
        return RecoveryAssessment(
            classification=RecoveryClassification.TOOL_RESULT_UNCERTAIN,
            action=RecoveryAction.STOP,
            tool_call_id=uncertain_tool_call_id,
        )

    if turn.status is not TurnStatus.WAITING_APPROVAL:
        if not _checkpoint_valid(
            turn,
            turn_events,
            checkpoint,
            workspace_id=workspace_id,
            workspace_base_commit=workspace_base_commit,
        ):
            return RecoveryAssessment(
                classification=RecoveryClassification.CHECKPOINT_INVALID,
                action=RecoveryAction.STOP,
            )

    if turn.status is TurnStatus.WAITING_APPROVAL:
        return RecoveryAssessment(
            classification=RecoveryClassification.WAIT_FOR_APPROVAL,
            action=RecoveryAction.WAIT_APPROVAL,
            step_id=_pending_approval_step(turn_events),
            checkpoint_id=(checkpoint.checkpoint_id if checkpoint is not None else None),
        )

    model_request = _unanswered_model_request(turn_events)
    if model_request is not None:
        return RecoveryAssessment(
            classification=RecoveryClassification.RETRY_MODEL_STEP,
            action=RecoveryAction.RETRY_MODEL,
            step_id=model_request.step_id,
            step_index=_step_index(model_request),
            checkpoint_id=(checkpoint.checkpoint_id if checkpoint is not None else None),
        )
    replayable_response = _replayable_model_response(turn_events)
    if replayable_response is not None:
        return RecoveryAssessment(
            classification=RecoveryClassification.SAFE_TO_CONTINUE,
            action=RecoveryAction.REPLAY_MODEL_OUTPUT,
            step_id=replayable_response.step_id,
            step_index=_step_index(replayable_response),
            checkpoint_id=(checkpoint.checkpoint_id if checkpoint is not None else None),
            model_output_artifact_id=_uuid(
                replayable_response.payload.get("model_output_artifact_id")
            ),
            model_output_sha256=replayable_response.payload.get(
                "model_output_sha256"
            ),
        )
    if _model_response_without_decision(turn_events):
        return RecoveryAssessment(
            classification=RecoveryClassification.CHECKPOINT_INVALID,
            action=RecoveryAction.STOP,
            step_id=_latest_step_id(turn_events),
        )

    latest_step = next(
        (
            event
            for event in reversed(turn_events)
            if event.step_id is not None
            and event.type is not EventType.CHECKPOINT_SAVED
        ),
        None,
    )
    return RecoveryAssessment(
        classification=RecoveryClassification.SAFE_TO_CONTINUE,
        action=RecoveryAction.CONTINUE,
        step_id=latest_step.step_id if latest_step is not None else None,
        step_index=_step_index(latest_step) if latest_step is not None else None,
        checkpoint_id=(checkpoint.checkpoint_id if checkpoint is not None else None),
    )


def _checkpoint_valid(
    turn: AgentTurn,
    events: Sequence[SessionEvent],
    checkpoint: TurnCheckpoint | None,
    *,
    workspace_id: UUID | None,
    workspace_base_commit: str | None,
) -> bool:
    if checkpoint is None:
        return False
    if checkpoint.session_id != turn.session_id or checkpoint.turn_id != turn.id:
        return False
    if checkpoint.workspace_ref is not None and (
        checkpoint.workspace_ref.workspace_id != workspace_id
        or checkpoint.workspace_ref.base_commit != workspace_base_commit
    ):
        return False
    max_sequence = max((event.sequence for event in events), default=0)
    if checkpoint.last_event_sequence > max_sequence:
        return False
    if not any(
        event.type is EventType.CHECKPOINT_SAVED
        and event.payload.get("checkpoint_id") == str(checkpoint.checkpoint_id)
        for event in events
    ):
        return False
    terminal_tools = {
        str(event.payload.get("tool_call_id"))
        for event in events
        if event.type
        in {
            EventType.TOOL_FINISHED,
            EventType.TOOL_FAILED,
            EventType.OBSERVATION_RECORDED,
        }
        and event.payload.get("tool_call_id") is not None
    }
    return all(
        str(tool_call_id) in terminal_tools
        for tool_call_id in checkpoint.completed_tool_call_ids
    )


def _uncertain_tool_call(events: Sequence[SessionEvent]) -> UUID | None:
    started: set[str] = set()
    for event in events:
        tool_call_id = event.payload.get("tool_call_id")
        if not isinstance(tool_call_id, str):
            continue
        if event.type is EventType.TOOL_STARTED:
            started.add(tool_call_id)
        elif event.type in {
            EventType.TOOL_FINISHED,
            EventType.TOOL_FAILED,
            EventType.OBSERVATION_RECORDED,
        }:
            started.discard(tool_call_id)
    if not started:
        return None
    try:
        return UUID(next(iter(started)))
    except ValueError:
        return None


def _unanswered_model_request(events: Sequence[SessionEvent]) -> SessionEvent | None:
    answered: set[UUID] = {
        event.step_id
        for event in events
        if event.type is EventType.MODEL_RESPONDED and event.step_id is not None
    }
    return next(
        (
            event
            for event in reversed(events)
            if event.type is EventType.MODEL_REQUESTED
            and event.step_id is not None
            and event.step_id not in answered
        ),
        None,
    )


def _model_response_without_decision(events: Sequence[SessionEvent]) -> bool:
    decided = {
        event.step_id
        for event in events
        if event.type in {EventType.DECISION_RECORDED, EventType.DECISION_REJECTED}
        and event.step_id is not None
    }
    return any(
        event.type is EventType.MODEL_RESPONDED
        and event.step_id is not None
        and event.step_id not in decided
        for event in events
    )


def _replayable_model_response(
    events: Sequence[SessionEvent],
) -> SessionEvent | None:
    decided = {
        event.step_id
        for event in events
        if event.type in {EventType.DECISION_RECORDED, EventType.DECISION_REJECTED}
        and event.step_id is not None
    }
    return next(
        (
            event
            for event in reversed(events)
            if event.type is EventType.MODEL_RESPONDED
            and event.step_id is not None
            and event.step_id not in decided
            and _valid_sha256(event.payload.get("model_output_sha256"))
            and isinstance(event.payload.get("model_output_artifact_id"), str)
        ),
        None,
    )


def _pending_approval_step(events: Sequence[SessionEvent]) -> UUID | None:
    return next(
        (
            event.step_id
            for event in reversed(events)
            if event.type is EventType.APPROVAL_REQUESTED
        ),
        None,
    )


def _latest_step_id(events: Sequence[SessionEvent]) -> UUID | None:
    return next(
        (
            event.step_id
            for event in reversed(events)
            if event.step_id is not None
        ),
        None,
    )


def _step_index(event: SessionEvent | None) -> int | None:
    if event is None:
        return None
    value = event.payload.get("step_index")
    return value if isinstance(value, int) and value > 0 else None


def _valid_sha256(value: object) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(character in "0123456789abcdef" for character in value)
    )


def _uuid(value: object) -> UUID | None:
    try:
        return UUID(str(value)) if value is not None else None
    except ValueError:
        return None
