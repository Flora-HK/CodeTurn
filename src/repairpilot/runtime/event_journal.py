from collections.abc import Callable
from datetime import datetime
from typing import cast
from uuid import UUID

from repairpilot.domain.base import DomainModel
from repairpilot.domain.enums import EventType
from repairpilot.domain.events import (
    ActionParsedEvent,
    ActionRejectedEvent,
    AgentEvent,
    ApprovalDeniedEvent,
    ApprovalGrantedEvent,
    ApprovalRequestedEvent,
    CheckpointSavedEvent,
    ContextCompactedEvent,
    ContextCompactionStartedEvent,
    EventBase,
    ModelRequestedEvent,
    ModelRespondedEvent,
    ObservationRecordedEvent,
    PolicyDecidedEvent,
    RunCancelledEvent,
    RunCompletedEvent,
    RunCreatedEvent,
    RunFailedEvent,
    RunResumedEvent,
    RunStartedEvent,
    ToolFailedEvent,
    ToolFinishedEvent,
    ToolStartedEvent,
)
from repairpilot.ports.event_store import EventStore

Clock = Callable[[], datetime]
IdFactory = Callable[[], UUID]

_EVENT_CLASSES: dict[EventType, type[EventBase]] = {
    EventType.RUN_CREATED: RunCreatedEvent,
    EventType.RUN_STARTED: RunStartedEvent,
    EventType.MODEL_REQUESTED: ModelRequestedEvent,
    EventType.MODEL_RESPONDED: ModelRespondedEvent,
    EventType.ACTION_PARSED: ActionParsedEvent,
    EventType.ACTION_REJECTED: ActionRejectedEvent,
    EventType.POLICY_DECIDED: PolicyDecidedEvent,
    EventType.APPROVAL_REQUESTED: ApprovalRequestedEvent,
    EventType.APPROVAL_GRANTED: ApprovalGrantedEvent,
    EventType.APPROVAL_DENIED: ApprovalDeniedEvent,
    EventType.TOOL_STARTED: ToolStartedEvent,
    EventType.TOOL_FINISHED: ToolFinishedEvent,
    EventType.TOOL_FAILED: ToolFailedEvent,
    EventType.OBSERVATION_RECORDED: ObservationRecordedEvent,
    EventType.CONTEXT_COMPACTION_STARTED: ContextCompactionStartedEvent,
    EventType.CONTEXT_COMPACTED: ContextCompactedEvent,
    EventType.CHECKPOINT_SAVED: CheckpointSavedEvent,
    EventType.RUN_RESUMED: RunResumedEvent,
    EventType.RUN_COMPLETED: RunCompletedEvent,
    EventType.RUN_FAILED: RunFailedEvent,
    EventType.RUN_CANCELLED: RunCancelledEvent,
}


class EventJournal:
    def __init__(
        self,
        *,
        run_id: UUID,
        event_store: EventStore,
        clock: Clock,
        id_factory: IdFactory,
        start_sequence: int = 0,
    ) -> None:
        if start_sequence < 0:
            raise ValueError("start_sequence cannot be negative")
        self._run_id = run_id
        self._event_store = event_store
        self._clock = clock
        self._id_factory = id_factory
        self._last_sequence = start_sequence

    @property
    def last_sequence(self) -> int:
        return self._last_sequence

    async def append(
        self,
        event_type: EventType,
        payload: DomainModel,
    ) -> AgentEvent:
        event_class = _EVENT_CLASSES[event_type]
        event = cast(
            AgentEvent,
            event_class.model_validate(
                {
                    "event_id": self._id_factory(),
                    "run_id": self._run_id,
                    "sequence": self._last_sequence + 1,
                    "created_at": self._clock(),
                    "type": event_type.value,
                    "payload": payload,
                }
            ),
        )
        await self._event_store.append(
            event,
            expected_last_sequence=self._last_sequence,
        )
        self._last_sequence = event.sequence
        return event
