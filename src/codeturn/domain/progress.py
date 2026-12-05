import hashlib
import json
from collections.abc import Sequence
from typing import cast
from uuid import UUID

from codeturn.domain.base import DomainModel
from codeturn.domain.enums import EventType, ToolCallStatus, ToolRisk
from codeturn.domain.event import SessionEvent


class NoProgressAssessment(DomainModel):
    reached_limit: bool
    streak: int
    step_id: UUID | None = None
    fingerprint_digest: str | None = None


def assess_no_progress(
    events: Sequence[SessionEvent],
    *,
    turn_id: UUID,
    limit: int,
) -> NoProgressAssessment:
    ordered = sorted(
        (event for event in events if event.turn_id == turn_id),
        key=lambda event: event.sequence,
    )
    risks: dict[str, ToolRisk] = {}
    started: set[str] = set()
    generation = 0
    streak = 0
    previous_key: str | None = None
    previous_step_id: UUID | None = None

    for event in ordered:
        tool_call_id = event.payload.get("tool_call_id")
        if not isinstance(tool_call_id, str):
            continue
        if event.type is EventType.POLICY_DECIDED:
            risk = event.payload.get("tool_risk")
            if isinstance(risk, str):
                try:
                    risks[tool_call_id] = ToolRisk(risk)
                except ValueError:
                    pass
        elif event.type is EventType.TOOL_STARTED:
            started.add(tool_call_id)
        elif event.type is EventType.OBSERVATION_RECORDED and tool_call_id in started:
            observation_value = event.payload.get("observation")
            if not isinstance(observation_value, dict):
                continue
            observation = cast(dict[str, object], observation_value)
            status = _string(observation.get("status"))
            if (
                status == ToolCallStatus.SUCCEEDED.value
                and risks.get(tool_call_id) is ToolRisk.WRITE
                and observation.get("made_progress") is True
            ):
                generation += 1
                streak = 0
                previous_key = None
                previous_step_id = None
                continue

            fingerprint = _observation_fingerprint(observation)
            key = hashlib.sha256(
                json.dumps(
                    {
                        "tool_name": event.payload.get("tool_name"),
                        "arguments_digest": event.payload.get("arguments_digest"),
                        "workspace_generation": generation,
                        "observation": fingerprint,
                    },
                    sort_keys=True,
                    separators=(",", ":"),
                ).encode("utf-8")
            ).hexdigest()
            streak = streak + 1 if key == previous_key else 1
            previous_key = key
            previous_step_id = event.step_id
            if streak >= limit:
                return NoProgressAssessment(
                    reached_limit=True,
                    streak=streak,
                    step_id=event.step_id,
                    fingerprint_digest=key,
                )

    return NoProgressAssessment(
        reached_limit=False,
        streak=streak,
        step_id=previous_step_id,
        fingerprint_digest=previous_key,
    )


def _observation_fingerprint(observation: dict[str, object]) -> dict[str, object]:
    return {
        "status": observation.get("status"),
        "structured_data": observation.get("structured_data", {}),
        "artifact_refs": observation.get("artifact_refs", ()),
        "truncated": observation.get("truncated", False),
        "error_code": observation.get("error_code"),
        "made_progress": observation.get("made_progress", False),
    }


def _string(value: object) -> str | None:
    return value if isinstance(value, str) else None
