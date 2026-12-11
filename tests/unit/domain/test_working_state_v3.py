from datetime import UTC, datetime
from uuid import UUID

from codeturn.domain.context_ledger import (
    AnchorKind,
    AnchorStatus,
    WorkingState,
)
from codeturn.domain.enums import EventType
from codeturn.domain.event import SessionEvent

NOW = datetime(2026, 12, 11, 12, tzinfo=UTC)
SESSION_ID = UUID(int=31_001)
TURN_ID = UUID(int=31_002)


def user_event(
    sequence: int,
    content: str,
    *,
    constraint: str | None = None,
) -> SessionEvent:
    payload: dict[str, object] = {"content": content}
    if constraint is not None:
        payload["constraint"] = constraint
    return SessionEvent(
        event_id=UUID(int=32_000 + sequence),
        session_id=SESSION_ID,
        turn_id=TURN_ID,
        sequence=sequence,
        type=EventType.USER_MESSAGE_RECORDED,
        created_at=NOW,
        payload=payload,
    )


def approval_event(sequence: int) -> SessionEvent:
    return SessionEvent(
        event_id=UUID(int=32_000 + sequence),
        session_id=SESSION_ID,
        turn_id=TURN_ID,
        sequence=sequence,
        type=EventType.APPROVAL_GRANTED,
        created_at=NOW,
        payload={"tool_call_id": str(UUID(int=33_001))},
    )


def test_working_state_v3_preserves_anchor_provenance() -> None:
    events = (
        user_event(
            1,
            "MUST preserve the public API",
            constraint="MUST preserve the public API",
        ),
        user_event(2, "Current request"),
        approval_event(3),
    )

    state = WorkingState.from_events(events, turn_id=TURN_ID)

    assert state.schema_version == "working-state-v3"
    assert state.session_goal_anchor.kind is AnchorKind.GOAL
    assert state.session_goal_anchor.text == "MUST preserve the public API"
    assert state.session_goal_anchor.source_event_ids == (events[0].event_id,)
    assert state.current_request_anchor.text == "Current request"
    assert state.constraints[0].source_event_ids == (events[0].event_id,)
    assert state.confirmed_decisions[0].kind is AnchorKind.DECISION
    assert state.confirmed_decisions[0].source_event_ids == (events[2].event_id,)
    assert state.confirmed_decisions[0].status is AnchorStatus.ACTIVE


def test_duplicate_constraint_merges_all_source_events() -> None:
    events = (
        user_event(
            1,
            "Fix the parser",
            constraint="Do not modify migrations",
        ),
        user_event(
            2,
            "Continue the parser fix",
            constraint="Do not modify migrations",
        ),
    )

    state = WorkingState.from_events(events, turn_id=TURN_ID)

    assert len(state.constraints) == 1
    assert state.constraints[0].source_event_ids == (
        events[0].event_id,
        events[1].event_id,
    )


def test_user_message_with_must_marker_becomes_source_anchored_constraint() -> None:
    event = user_event(1, "Do not modify database migrations")

    state = WorkingState.from_events((event,), turn_id=TURN_ID)

    assert state.constraints[0].text == "Do not modify database migrations"
    assert state.constraints[0].source_event_ids == (event.event_id,)


def test_long_goal_and_constraint_are_preserved_without_truncation() -> None:
    goal = "goal-" * 2_000
    constraint = "MUST keep " + ("evidence-" * 400)
    event = user_event(1, goal, constraint=constraint)

    state = WorkingState.from_events((event,), turn_id=TURN_ID)

    assert state.session_goal_anchor.text == goal
    assert state.current_request_anchor.text == goal
    assert state.constraints[0].text == constraint
