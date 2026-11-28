from typing import Any, cast

from repairpilot.api.schemas import (
    ArtifactResponse,
    BudgetResponse,
    BudgetUsageResponse,
    EventResponse,
    RunOutcomeResponse,
    RunResponse,
)
from repairpilot.domain.artifacts import ArtifactRef
from repairpilot.domain.events import AgentEvent
from repairpilot.domain.run import AgentRun


def run_response(run: AgentRun) -> RunResponse:
    return RunResponse(
        id=run.id,
        status=run.status,
        version=run.version,
        task_summary=_bounded(run.spec.task, 500),
        repository_ref=_bounded(run.spec.repo_ref, 256),
        base_commit=run.spec.base_commit,
        test_command=run.spec.test_command,
        provider_profile=run.spec.provider_profile,
        current_step=run.current_step,
        tool_call_count=run.tool_call_count,
        last_event_sequence=run.last_event_sequence,
        budget=BudgetResponse.model_validate(run.budget.model_dump()),
        budget_usage=BudgetUsageResponse.model_validate(run.budget_usage.model_dump()),
        workspace_state=run.workspace_ref.state,
        outcome=(
            RunOutcomeResponse.model_validate(run.outcome.model_dump(mode="json"))
            if run.outcome is not None
            else None
        ),
        failure_code=run.failure_code,
        created_at=run.created_at,
        updated_at=run.updated_at,
        completed_at=run.completed_at,
    )


def artifact_response(artifact: ArtifactRef) -> ArtifactResponse:
    return ArtifactResponse(
        artifact_id=artifact.artifact_id,
        run_id=artifact.run_id,
        kind=artifact.kind.value,
        media_type=artifact.media_type,
        size_bytes=artifact.size_bytes,
        sha256=artifact.sha256,
        created_at=artifact.created_at,
    )


def event_response(event: AgentEvent) -> EventResponse:
    return EventResponse(
        event_id=event.event_id,
        run_id=event.run_id,
        sequence=event.sequence,
        type=event.type,
        schema_version=event.schema_version,
        created_at=event.created_at,
        causation_id=event.causation_id,
        correlation_id=event.correlation_id,
        payload=_event_payload(event.type, event.payload.model_dump(mode="json")),
    )


def _event_payload(event_type: str, payload: dict[str, Any]) -> dict[str, Any]:
    if event_type == "RUN_CREATED":
        spec = payload["spec"]
        return {
            "task_summary": _bounded(str(spec["task"]), 500),
            "repo_ref": _bounded(str(spec["repo_ref"]), 256),
            "test_command": spec["test_command"],
            "budget": payload["budget"],
        }
    if event_type == "ACTION_PARSED":
        action = payload["action"]
        projected = {
            "step": payload["step"],
            "action_type": action["type"],
        }
        if action.get("tool_name") is not None:
            projected["tool_name"] = action["tool_name"]
        if action.get("reason") is not None:
            projected["reason"] = _bounded(str(action["reason"]), 500)
        if action.get("summary") is not None:
            projected["summary"] = _bounded(str(action["summary"]), 500)
        return projected
    if event_type in {"TOOL_FINISHED", "OBSERVATION_RECORDED"}:
        observation = payload.get("observation")
        if isinstance(observation, dict):
            payload = {
                **payload,
                "observation": _observation(cast(dict[str, Any], observation)),
            }
        return payload
    return payload


def _observation(observation: dict[str, Any]) -> dict[str, Any]:
    allowed = (
        "status",
        "summary",
        "artifact_refs",
        "truncated",
        "error_code",
        "duration_ms",
    )
    return {key: observation[key] for key in allowed if key in observation}


def _bounded(value: str, limit: int) -> str:
    return value if len(value) <= limit else f"{value[: limit - 3]}..."
