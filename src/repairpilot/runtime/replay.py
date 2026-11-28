from collections.abc import Iterable
from uuid import UUID

from repairpilot.domain.actions import RequestApprovalAction, ToolCallAction
from repairpilot.domain.checkpoint import Checkpoint
from repairpilot.domain.enums import TestStatus
from repairpilot.domain.errors import CheckpointInvalid
from repairpilot.domain.events import (
    ActionParsedPayload,
    AgentEvent,
    ObservationRecordedPayload,
    PolicyDecidedPayload,
    ToolFailedPayload,
    ToolFinishedPayload,
    ToolStartedPayload,
)
from repairpilot.domain.tooling import Observation, arguments_digest
from repairpilot.runtime.context_models import ContextSummary, ContextToolRecord
from repairpilot.runtime.loop_state import LoopState


class EventReplay:
    def reconstruct(
        self,
        checkpoint: Checkpoint,
        events: Iterable[AgentEvent],
        context_summary: ContextSummary | None,
    ) -> LoopState:
        observations: list[Observation] = []
        records: list[ContextToolRecord] = []
        completed = set(checkpoint.completed_tool_call_ids)
        tool_info: dict[UUID, tuple[str, str]] = {}
        started: set[UUID] = set()
        last_test_status = checkpoint.last_test_status
        pending_digest: str | None = None

        for event in events:
            payload = event.payload
            if isinstance(payload, ActionParsedPayload):
                if isinstance(payload.action, (ToolCallAction, RequestApprovalAction)):
                    pending_digest = arguments_digest(payload.action.arguments)
            elif isinstance(payload, PolicyDecidedPayload):
                tool_info[payload.tool_call_id] = (
                    payload.tool_name,
                    pending_digest or "0" * 64,
                )
                pending_digest = None
            elif isinstance(payload, ToolStartedPayload):
                started.add(payload.tool_call_id)
                tool_info[payload.tool_call_id] = (
                    payload.tool_name,
                    payload.arguments_digest,
                )
            elif isinstance(payload, (ToolFinishedPayload, ToolFailedPayload)):
                tool_info.setdefault(
                    payload.tool_call_id,
                    (payload.tool_name, "0" * 64),
                )
            elif isinstance(payload, ObservationRecordedPayload):
                tool_info_value = tool_info.get(payload.tool_call_id)
                if tool_info_value is None:
                    raise CheckpointInvalid("tool observation lacks tool metadata")
                tool_name, digest = tool_info_value
                record = ContextToolRecord(
                    tool_call_id=payload.tool_call_id,
                    tool_name=tool_name,
                    arguments_digest=digest,
                    observation=payload.observation,
                )
                observations.append(payload.observation)
                records.append(record)
                completed.add(payload.tool_call_id)
                started.discard(payload.tool_call_id)
                if tool_name == "run_tests":
                    exit_code = payload.observation.structured_data.get("exit_code")
                    last_test_status = (
                        TestStatus.PASSED
                        if exit_code == 0
                        else TestStatus.FAILED
                        if isinstance(exit_code, int)
                        else TestStatus.UNKNOWN
                    )

        if started:
            raise CheckpointInvalid("tool started without terminal observation")
        return LoopState(
            observations=tuple(observations),
            records=tuple(records),
            context_summary=context_summary,
            context_summary_artifact_id=checkpoint.context_summary_artifact_id,
            completed_tool_call_ids=frozenset(completed),
            last_test_status=last_test_status,
            next_step=checkpoint.next_step,
        )
