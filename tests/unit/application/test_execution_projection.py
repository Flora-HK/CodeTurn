from datetime import UTC, datetime
from uuid import UUID

from codeturn.application.execution_projection import project_execution_plan
from codeturn.domain.enums import EventType, TurnStatus
from codeturn.domain.event import SessionEvent

SESSION_ID = UUID(int=1)
TURN_ID = UUID(int=2)
STEP_IDS = (UUID(int=11), UUID(int=12), UUID(int=13))
TOOL_CALL_IDS = (UUID(int=21), UUID(int=22))
BASE_TIME = datetime(2026, 12, 5, 10, tzinfo=UTC)


def event(
    sequence: int,
    event_type: EventType,
    *,
    step_id: UUID | None = None,
    payload: dict | None = None,
) -> SessionEvent:
    return SessionEvent(
        event_id=UUID(int=1000 + sequence),
        session_id=SESSION_ID,
        turn_id=TURN_ID,
        step_id=step_id,
        sequence=sequence,
        type=event_type,
        created_at=BASE_TIME,
        payload=payload or {},
    )


def tool_events(
    start_sequence: int,
    step_id: UUID,
    tool_call_id: UUID,
) -> tuple[SessionEvent, ...]:
    payload = {
        "tool_call_id": str(tool_call_id),
        "tool_name": "read_file",
        "arguments_digest": "a" * 64,
    }
    return (
        event(
            start_sequence,
            EventType.DECISION_RECORDED,
            step_id=step_id,
            payload={
                **payload,
                "decision_type": "CALL_TOOL",
                "arguments_preview": {"path": "README.md"},
            },
        ),
        event(
            start_sequence + 1,
            EventType.POLICY_DECIDED,
            step_id=step_id,
            payload={**payload, "decision": "ALLOW", "tool_risk": "READ"},
        ),
        event(start_sequence + 2, EventType.TOOL_STARTED, step_id=step_id, payload=payload),
        event(
            start_sequence + 3,
            EventType.TOOL_FINISHED,
            step_id=step_id,
            payload={
                **payload,
                "observation": {
                    "status": "SUCCEEDED",
                    "summary": "read README.md",
                    "structured_data": {},
                    "artifact_refs": [],
                    "truncated": False,
                    "duration_ms": 2,
                    "error_code": None,
                    "made_progress": True,
                },
            },
        ),
        event(
            start_sequence + 4,
            EventType.OBSERVATION_RECORDED,
            step_id=step_id,
            payload={
                **payload,
                "observation": {
                    "status": "SUCCEEDED",
                    "summary": "read README.md",
                    "structured_data": {},
                    "artifact_refs": [],
                    "truncated": False,
                    "duration_ms": 2,
                    "error_code": None,
                    "made_progress": True,
                },
            },
        ),
    )


def test_event_replay_reconstructs_three_ordered_steps() -> None:
    output_artifact_id = UUID(int=40)
    output_sha256 = "b" * 64
    events = [
        event(1, EventType.MODEL_REQUESTED, step_id=STEP_IDS[0], payload={"step_index": 1}),
        event(
            2,
            EventType.MODEL_RESPONDED,
            step_id=STEP_IDS[0],
            payload={
                "model_output_artifact_id": str(output_artifact_id),
                "model_output_sha256": output_sha256,
            },
        ),
        *tool_events(3, STEP_IDS[0], TOOL_CALL_IDS[0]),
        event(8, EventType.MODEL_REQUESTED, step_id=STEP_IDS[1], payload={"step_index": 2}),
        event(9, EventType.MODEL_RESPONDED, step_id=STEP_IDS[1]),
        *tool_events(10, STEP_IDS[1], TOOL_CALL_IDS[1]),
        event(15, EventType.MODEL_REQUESTED, step_id=STEP_IDS[2], payload={"step_index": 3}),
        event(16, EventType.MODEL_RESPONDED, step_id=STEP_IDS[2]),
        event(
            17,
            EventType.DECISION_RECORDED,
            step_id=STEP_IDS[2],
            payload={"decision_type": "RESPOND"},
        ),
        event(
            18,
            EventType.ASSISTANT_MESSAGE_RECORDED,
            step_id=STEP_IDS[2],
            payload={"message_id": str(UUID(int=50))},
        ),
        event(19, EventType.TURN_COMPLETED, step_id=STEP_IDS[2]),
    ]

    plan = project_execution_plan(
        events,
        turn_id=TURN_ID,
        turn_status=TurnStatus.COMPLETED,
        last_event_sequence=19,
    )

    assert [step.step_index for step in plan.steps] == [1, 2, 3]
    assert [step.step_id for step in plan.steps] == list(STEP_IDS)
    assert [step.tool.tool_name if step.tool is not None else None for step in plan.steps] == [
        "read_file",
        "read_file",
        None,
    ]
    assert plan.steps[2].decision_type == "RESPOND"
    assert plan.steps[0].model_output_artifact_id == output_artifact_id
    assert plan.steps[0].model_output_sha256 == output_sha256
    assert plan.current_step_id == STEP_IDS[2]
    assert plan.completed_steps == 3
    assert plan.next_action == "STOP"
    assert [step.progress_status for step in plan.steps] == [
        "EVIDENCE",
        "EVIDENCE",
        "RESPONDED",
    ]


def test_execution_plan_marks_no_progress_step_and_failure() -> None:
    events = [
        event(1, EventType.MODEL_REQUESTED, step_id=STEP_IDS[0], payload={"step_index": 1}),
        event(2, EventType.MODEL_RESPONDED, step_id=STEP_IDS[0]),
        *tool_events(3, STEP_IDS[0], TOOL_CALL_IDS[0]),
        event(8, EventType.MODEL_REQUESTED, step_id=STEP_IDS[1], payload={"step_index": 2}),
        event(9, EventType.MODEL_RESPONDED, step_id=STEP_IDS[1]),
        *tool_events(10, STEP_IDS[1], TOOL_CALL_IDS[1]),
        event(
            15,
            EventType.TURN_FAILED,
            step_id=STEP_IDS[1],
            payload={"error_code": "NO_PROGRESS"},
        ),
    ]

    plan = project_execution_plan(
        events,
        turn_id=TURN_ID,
        turn_status=TurnStatus.FAILED,
        last_event_sequence=15,
        no_progress_limit=2,
    )

    assert plan.failure_code == "NO_PROGRESS"
    assert plan.steps[0].progress_status == "EVIDENCE"
    assert plan.steps[1].progress_status == "NO_PROGRESS"
    assert plan.steps[1].no_progress_streak == 2


def test_step_projection_includes_multiple_tool_calls() -> None:
    step_id = STEP_IDS[0]
    events = (
        event(1, EventType.MODEL_REQUESTED, step_id=step_id, payload={"step_index": 1}),
        event(2, EventType.MODEL_RESPONDED, step_id=step_id),
        *tool_events(3, step_id, TOOL_CALL_IDS[0]),
        *tool_events(8, step_id, TOOL_CALL_IDS[1]),
    )

    plan = project_execution_plan(
        events,
        turn_id=TURN_ID,
        turn_status=TurnStatus.RUNNING,
        last_event_sequence=12,
        no_progress_limit=3,
    )

    step = plan.steps[0]
    assert [tool.tool_call_id for tool in step.tools] == list(TOOL_CALL_IDS)
    assert step.tool == step.tools[0]
