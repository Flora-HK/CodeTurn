from datetime import UTC, datetime
from uuid import UUID

from codeturn.domain.enums import EventType
from codeturn.domain.event import SessionEvent
from codeturn.runtime.turn_runner import (
    _observed_provider_call_ids,
    _step_for_iteration,
    _unanswered_model_request,
)

NOW = datetime(2026, 12, 9, 10, tzinfo=UTC)
SESSION_ID = UUID(int=3001)
OLD_TURN_ID = UUID(int=3002)
NEW_TURN_ID = UUID(int=3003)
OLD_STEP_ID = UUID(int=3004)


def event(
    sequence: int,
    event_type: EventType,
    *,
    turn_id: UUID,
    step_id: UUID | None = None,
) -> SessionEvent:
    return SessionEvent(
        event_id=UUID(int=4000 + sequence),
        session_id=SESSION_ID,
        turn_id=turn_id,
        step_id=step_id,
        sequence=sequence,
        type=event_type,
        created_at=NOW,
        payload={"step_index": 1},
    )


def test_unanswered_model_request_is_scoped_to_current_turn() -> None:
    events = (
        event(
            1,
            EventType.MODEL_REQUESTED,
            turn_id=OLD_TURN_ID,
            step_id=OLD_STEP_ID,
        ),
        event(2, EventType.TURN_STARTED, turn_id=NEW_TURN_ID),
    )

    assert _unanswered_model_request(events, turn_id=NEW_TURN_ID) is None
    step, resuming = _step_for_iteration(
        events,
        turn_id=NEW_TURN_ID,
        current_step=0,
        id_factory=lambda: UUID(int=5001),
    )
    assert resuming is False
    assert step.step_id == UUID(int=5001)


def test_observed_provider_call_ids_are_scoped_to_one_step() -> None:
    first_step = UUID(int=6001)
    second_step = UUID(int=6002)
    tool_call_id = UUID(int=6003)
    events = (
        event(
            1,
            EventType.DECISION_RECORDED,
            turn_id=OLD_TURN_ID,
            step_id=first_step,
        ).model_copy(
            update={
                "payload": {
                    "tool_call_id": str(tool_call_id),
                    "provider_call_id": "reused-call-id",
                }
            }
        ),
        event(
            2,
            EventType.OBSERVATION_RECORDED,
            turn_id=OLD_TURN_ID,
            step_id=first_step,
        ).model_copy(
            update={
                "payload": {
                    "tool_call_id": str(tool_call_id),
                }
            }
        ),
    )

    assert _observed_provider_call_ids(events, step_id=first_step) == {
        "reused-call-id"
    }
    assert _observed_provider_call_ids(events, step_id=second_step) == set()
