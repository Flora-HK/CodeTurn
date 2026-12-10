from collections.abc import Sequence
from typing import cast
from uuid import UUID

from pydantic import Field

from codeturn.domain.base import DomainModel
from codeturn.domain.enums import EventType, StepPhase, TurnStatus
from codeturn.domain.event import SessionEvent
from codeturn.domain.progress import assess_no_progress


class ToolProjection(DomainModel):
    tool_call_id: UUID | None = None
    provider_call_id: str | None = None
    tool_name: str | None = None
    tool_risk: str | None = None
    arguments_digest: str | None = None
    arguments_preview: dict[str, object] = Field(default_factory=dict)
    policy_decision: str | None = None
    approval_status: str | None = None
    observation_event_id: UUID | None = None
    observation_status: str | None = None
    artifact_refs: tuple[UUID, ...] = ()


class StepProjection(DomainModel):
    step_id: UUID
    step_index: int
    phase: StepPhase
    decision_type: str | None = None
    model_response_event_id: UUID | None = None
    model_output_artifact_id: UUID | None = None
    model_output_sha256: str | None = None
    tool: ToolProjection | None = None
    tools: tuple[ToolProjection, ...] = ()
    failure_code: str | None = None
    progress_status: str
    no_progress_streak: int
    event_sequences: tuple[int, ...] = ()


class ExecutionPlanProjection(DomainModel):
    turn_id: UUID
    turn_status: TurnStatus
    last_event_sequence: int
    current_step_id: UUID | None
    next_action: str
    completed_steps: int
    steps: tuple[StepProjection, ...]
    failure_code: str | None = None


def project_execution_plan(
    events: Sequence[SessionEvent],
    *,
    turn_id: UUID,
    turn_status: TurnStatus,
    last_event_sequence: int,
    no_progress_limit: int = 3,
) -> ExecutionPlanProjection:
    turn_events = sorted(
        (
            event
            for event in events
            if event.turn_id == turn_id and event.step_id is not None
        ),
        key=lambda event: event.sequence,
    )
    by_step: dict[UUID, list[SessionEvent]] = {}
    order: list[UUID] = []
    for event in turn_events:
        assert event.step_id is not None
        if event.step_id not in by_step:
            by_step[event.step_id] = []
            order.append(event.step_id)
        by_step[event.step_id].append(event)

    progress = assess_no_progress(events, turn_id=turn_id, limit=no_progress_limit)
    steps = tuple(
        _project_step(
            events,
            fallback_index=index,
            no_progress_step_id=progress.step_id if progress.reached_limit else None,
            no_progress_streak=progress.streak if progress.reached_limit else 0,
        )
        for index, (_, events) in enumerate(by_step.items(), start=1)
    )
    terminal = turn_status in {
        TurnStatus.COMPLETED,
        TurnStatus.FAILED,
        TurnStatus.CANCELLED,
    }
    return ExecutionPlanProjection(
        turn_id=turn_id,
        turn_status=turn_status,
        last_event_sequence=last_event_sequence,
        current_step_id=order[-1] if order else None,
        next_action="STOP" if terminal else _next_action(steps),
        completed_steps=sum(
            any(event.type is EventType.MODEL_RESPONDED for event in events)
            for events in by_step.values()
        ),
        steps=steps,
        failure_code=_turn_failure(events),
    )


def _project_step(
    events: list[SessionEvent],
    *,
    fallback_index: int,
    no_progress_step_id: UUID | None,
    no_progress_streak: int,
) -> StepProjection:
    step_id = events[0].step_id
    assert step_id is not None
    requested = next(
        (event for event in events if event.type is EventType.MODEL_REQUESTED),
        None,
    )
    step_index = int(
        (requested.payload.get("step_index") if requested is not None else None)
        or fallback_index
    )
    decision = next(
        (event for event in events if event.type is EventType.DECISION_RECORDED),
        None,
    )
    response = next(
        (event for event in events if event.type is EventType.MODEL_RESPONDED),
        None,
    )
    tools = _project_tools(events)
    return StepProjection(
        step_id=step_id,
        step_index=step_index,
        phase=_phase(events),
        decision_type=_string(decision.payload.get("decision_type") if decision else None),
        model_response_event_id=response.event_id if response is not None else None,
        model_output_artifact_id=_uuid(
            response.payload.get("model_output_artifact_id")
            if response is not None
            else None
        ),
        model_output_sha256=_string(
            response.payload.get("model_output_sha256")
            if response is not None
            else None
        ),
        tool=tools[0] if tools else None,
        tools=tools,
        failure_code=_step_failure(events),
        progress_status=_progress_status(
            events,
            no_progress_step_id=no_progress_step_id,
        ),
        no_progress_streak=(
            no_progress_streak if step_id == no_progress_step_id else 0
        ),
        event_sequences=tuple(event.sequence for event in events),
    )


def _project_tools(events: list[SessionEvent]) -> tuple[ToolProjection, ...]:
    decisions = {
        str(event.payload.get("tool_call_id")): event
        for event in events
        if event.type is EventType.DECISION_RECORDED
        and event.payload.get("tool_call_id") is not None
    }
    policies = {
        str(event.payload.get("tool_call_id")): event
        for event in events
        if event.type is EventType.POLICY_DECIDED
        and event.payload.get("tool_call_id") is not None
    }
    started = {
        str(event.payload.get("tool_call_id")): event
        for event in events
        if event.type is EventType.TOOL_STARTED
        and event.payload.get("tool_call_id") is not None
    }
    terminal = {
        str(event.payload.get("tool_call_id")): event
        for event in events
        if event.type
        in {
            EventType.TOOL_FINISHED,
            EventType.TOOL_FAILED,
            EventType.OBSERVATION_RECORDED,
        }
        and event.payload.get("tool_call_id") is not None
    }
    approvals = {
        str(event.payload.get("tool_call_id")): event
        for event in events
        if event.type in {EventType.APPROVAL_GRANTED, EventType.APPROVAL_DENIED}
        and event.payload.get("tool_call_id") is not None
    }
    ordered_ids: list[str] = []
    for event in events:
        tool_call_id = event.payload.get("tool_call_id")
        if isinstance(tool_call_id, str) and tool_call_id not in ordered_ids:
            ordered_ids.append(tool_call_id)

    tools: list[ToolProjection] = []
    for tool_call_id in ordered_ids:
        decision = decisions.get(tool_call_id)
        policy = policies.get(tool_call_id)
        running = started.get(tool_call_id)
        observed = terminal.get(tool_call_id)
        approved = approvals.get(tool_call_id)
        tool_payload = (
            observed.payload
            if observed is not None
            else running.payload
            if running is not None
            else policy.payload
            if policy is not None
            else decision.payload
            if decision is not None
            else {}
        )
        observation_value = (
            observed.payload.get("observation") if observed is not None else None
        )
        observation = (
            cast(dict[str, object], observation_value)
            if isinstance(observation_value, dict)
            else None
        )
        tools.append(
            ToolProjection(
                tool_call_id=_uuid(tool_call_id),
                provider_call_id=_string(
                    decision.payload.get("provider_call_id")
                    if decision is not None
                    else None
                ),
                tool_name=_string(tool_payload.get("tool_name")),
                tool_risk=_string(
                    policy.payload.get("tool_risk") if policy is not None else None
                ),
                arguments_digest=_string(tool_payload.get("arguments_digest")),
                arguments_preview=_dict(
                    decision.payload.get("arguments_preview")
                    if decision is not None
                    else None
                ),
                policy_decision=_string(
                    policy.payload.get("decision") if policy is not None else None
                ),
                approval_status=(
                    approved.type.value.replace("APPROVAL_", "")
                    if approved is not None
                    else None
                ),
                observation_event_id=(
                    observed.event_id if observed is not None else None
                ),
                observation_status=(
                    _string(observation.get("status"))
                    if observation is not None
                    else None
                ),
                artifact_refs=(
                    _uuid_tuple(observation.get("artifact_refs"))
                    if observation
                    else ()
                ),
            )
        )
    return tuple(tools)


def _progress_status(
    events: list[SessionEvent],
    *,
    no_progress_step_id: UUID | None,
) -> str:
    step_id = events[0].step_id
    if step_id is not None and step_id == no_progress_step_id:
        return "NO_PROGRESS"
    if any(event.type is EventType.ASSISTANT_MESSAGE_RECORDED for event in events):
        return "RESPONDED"
    if any(event.type is EventType.TOOL_FAILED for event in events):
        return "FAILED"
    if any(event.type is EventType.OBSERVATION_RECORDED for event in events):
        return "EVIDENCE"
    return "PENDING"


def _phase(events: list[SessionEvent]) -> StepPhase:
    if any(
        event.type in {EventType.DECISION_REJECTED, EventType.TOOL_FAILED}
        for event in events
    ):
        return StepPhase.FAILED
    if any(event.type is EventType.ASSISTANT_MESSAGE_RECORDED for event in events):
        return StepPhase.RESPONDED
    if any(event.type is EventType.OBSERVATION_RECORDED for event in events):
        return StepPhase.OBSERVED
    if any(event.type is EventType.TOOL_STARTED for event in events):
        return StepPhase.TOOL_RUNNING
    if any(
        event.type in {EventType.APPROVAL_GRANTED}
        or event.type is EventType.POLICY_DECIDED
        and event.payload.get("decision") == "ALLOW"
        for event in events
    ):
        return StepPhase.TOOL_READY
    if any(event.type is EventType.APPROVAL_REQUESTED for event in events):
        return StepPhase.WAITING_APPROVAL
    if any(event.type is EventType.DECISION_RECORDED for event in events):
        return StepPhase.AWAITING_POLICY
    if any(event.type is EventType.MODEL_RESPONDED for event in events):
        return StepPhase.MODEL_RESPONDED
    return StepPhase.AWAITING_MODEL


def _next_action(steps: tuple[StepProjection, ...]) -> str:
    if not steps:
        return "REQUEST_MODEL"
    phase = steps[-1].phase
    return {
        StepPhase.AWAITING_MODEL: "AWAIT_MODEL",
        StepPhase.MODEL_RESPONDED: "PARSE_MODEL_OUTPUT",
        StepPhase.AWAITING_POLICY: "EVALUATE_POLICY",
        StepPhase.WAITING_APPROVAL: "WAIT_APPROVAL",
        StepPhase.TOOL_READY: "EXECUTE_TOOL",
        StepPhase.TOOL_RUNNING: "AWAIT_TOOL",
        StepPhase.OBSERVED: "CONTINUE",
        StepPhase.RESPONDED: "FINALIZE_RESPONSE",
        StepPhase.FAILED: "STOP",
        StepPhase.INVALID: "STOP",
    }[phase]


def _turn_failure(events: Sequence[SessionEvent]) -> str | None:
    failed = next(
        (event for event in reversed(tuple(events)) if event.type is EventType.TURN_FAILED),
        None,
    )
    return _string(failed.payload.get("error_code")) if failed is not None else None


def _step_failure(events: Sequence[SessionEvent]) -> str | None:
    rejected = next(
        (event for event in reversed(tuple(events)) if event.type is EventType.DECISION_REJECTED),
        None,
    )
    if rejected is not None:
        return _string(rejected.payload.get("error_code"))
    terminal = next(
        (event for event in reversed(tuple(events)) if event.type is EventType.TOOL_FAILED),
        None,
    )
    if terminal is not None and isinstance(terminal.payload.get("observation"), dict):
        return _string(terminal.payload["observation"].get("error_code"))
    return None


def _string(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _uuid(value: object) -> UUID | None:
    try:
        return UUID(str(value)) if value is not None else None
    except ValueError:
        return None


def _dict(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        return {}
    return {
        str(key): item
        for key, item in cast(dict[object, object], value).items()
    }


def _uuid_tuple(value: object) -> tuple[UUID, ...]:
    if not isinstance(value, (tuple, list)):
        return ()
    refs: list[UUID] = []
    for item in cast(tuple[object, ...] | list[object], value):
        parsed = _uuid(item)
        if parsed is not None:
            refs.append(parsed)
    return tuple(refs)
