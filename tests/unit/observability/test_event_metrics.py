from datetime import UTC, datetime, timedelta
from uuid import UUID

from codeturn.domain.enums import EventType
from codeturn.domain.event import SessionEvent
from codeturn.observability import project_event_metrics

SESSION_ID = UUID(int=100)
TURN_ID = UUID(int=101)
BASE_TIME = datetime(2026, 12, 5, 10, tzinfo=UTC)


def event(
    sequence: int,
    event_type: EventType,
    *,
    turn_id: UUID = TURN_ID,
    payload: dict | None = None,
    milliseconds: int = 0,
) -> SessionEvent:
    return SessionEvent(
        event_id=UUID(int=sequence + 1000),
        session_id=SESSION_ID,
        turn_id=turn_id,
        sequence=sequence,
        type=event_type,
        created_at=BASE_TIME + timedelta(milliseconds=milliseconds),
        payload=payload or {},
    )


def test_event_metrics_project_turn_model_tool_approval_and_context_signals() -> None:
    tool_call_id = str(UUID(int=300))
    events = (
        event(1, EventType.TURN_QUEUED),
        event(2, EventType.TURN_STARTED, milliseconds=10),
        event(3, EventType.MODEL_REQUESTED, milliseconds=20),
        event(
            4,
            EventType.MODEL_RESPONDED,
            milliseconds=120,
            payload={"input_tokens": 10, "output_tokens": 5, "cost_usd": "0.01"},
        ),
        event(
            5,
            EventType.POLICY_DECIDED,
            payload={"tool_call_id": tool_call_id, "reason_code": "TOOL_ARGUMENT_INVALID"},
        ),
        event(
            6,
            EventType.TOOL_STARTED,
            milliseconds=130,
            payload={"tool_call_id": tool_call_id, "tool_name": "read_file"},
        ),
        event(
            7,
            EventType.TOOL_FINISHED,
            milliseconds=180,
            payload={"tool_call_id": tool_call_id, "duration_ms": 50},
        ),
        event(
            8,
            EventType.APPROVAL_REQUESTED,
            milliseconds=200,
            payload={"tool_call_id": tool_call_id},
        ),
        event(
            9,
            EventType.APPROVAL_GRANTED,
            milliseconds=450,
            payload={"tool_call_id": tool_call_id},
        ),
        event(10, EventType.CONTEXT_COMPACTION_STARTED, milliseconds=500),
        event(11, EventType.CONTEXT_COMPACTED, milliseconds=600),
        event(12, EventType.TURN_COMPLETED, milliseconds=1000),
        event(
            13,
            EventType.TURN_FAILED,
            turn_id=UUID(int=102),
            milliseconds=1100,
            payload={"error_code": "MODEL_ERROR"},
        ),
        event(
            14,
            EventType.TURN_FAILED,
            turn_id=UUID(int=103),
            milliseconds=1200,
            payload={"error_code": "BUDGET_EXHAUSTED", "budget_kind": "STEPS"},
        ),
        event(
            15,
            EventType.TURN_FAILED,
            turn_id=UUID(int=104),
            milliseconds=1300,
            payload={"error_code": "NO_PROGRESS"},
        ),
    )

    metrics = project_event_metrics(events)

    assert metrics.turns.completed == 1
    assert metrics.turns.failed == 3
    assert metrics.models.requests == 1
    assert metrics.models.responses == 1
    assert metrics.models.errors == 1
    assert metrics.models.input_tokens == 10
    assert metrics.models.output_tokens == 5
    assert metrics.models.latency_ms.p50_ms == 100
    assert metrics.tools.started == 1
    assert metrics.tools.succeeded == 1
    assert metrics.tools.invalid_arguments == 1
    assert metrics.tools.latency_ms.p50_ms == 50
    assert metrics.approvals.requested == 1
    assert metrics.approvals.granted == 1
    assert metrics.approvals.wait_ms.p50_ms == 250
    assert metrics.context.compactions_started == 1
    assert metrics.context.compactions_completed == 1
    assert metrics.context.budget_exhaustions == 1
    assert metrics.budgets.exhaustions_by_kind["STEPS"] == 1
    assert metrics.budgets.no_progress_stops == 1


def test_metrics_project_context_selection_reactive_rebuild_and_memory_events() -> None:
    events = (
        event(
            1,
            EventType.MODEL_REQUESTED,
            payload={
                "request_generation": 1,
                "request_reason": "INITIAL",
                "context_manifest": {
                    "selected_candidates": [{"sequence": 1}, {"sequence": 2}],
                    "omitted_candidates": [{"sequence": 3}],
                },
            },
        ),
        event(
            2,
            EventType.MODEL_REQUESTED,
            turn_id=UUID(int=105),
            payload={
                "request_generation": 2,
                "request_reason": "REACTIVE_REBUILD",
                "context_manifest": {
                    "selected_candidate_count": 2,
                    "omitted_candidate_count": 1,
                },
            },
        ),
        event(
            3,
            EventType.MEMORY_ADMITTED,
            payload={"memory_id": str(UUID(int=400))},
        ),
        event(
            4,
            EventType.MEMORY_ADMITTED,
            payload={"memory_id": str(UUID(int=401))},
        ),
        event(
            5,
            EventType.MEMORY_REVOKED,
            payload={"memory_id": str(UUID(int=400))},
        ),
    )

    metrics = project_event_metrics(events)

    assert metrics.context.selected_candidates == 4
    assert metrics.context.omitted_candidates == 2
    assert metrics.context.reactive_rebuilds == 1
    assert metrics.memory.admitted == 2
    assert metrics.memory.revoked == 1
