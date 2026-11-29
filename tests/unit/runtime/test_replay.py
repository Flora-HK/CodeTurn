from datetime import UTC, datetime
from uuid import UUID

import pytest

from repairpilot.domain.actions import ToolCallAction
from repairpilot.domain.checkpoint import Checkpoint
from repairpilot.domain.enums import (
    ApprovalDecision,
    EventType,
    PolicyDecision,
    ToolCallStatus,
)
from repairpilot.domain.errors import CheckpointInvalid
from repairpilot.domain.events import (
    ActionParsedPayload,
    ApprovalGrantedPayload,
    ApprovalRequestedPayload,
    ObservationRecordedPayload,
    PolicyDecidedPayload,
    ToolFinishedPayload,
    ToolStartedPayload,
)
from repairpilot.domain.tooling import Observation, arguments_digest
from repairpilot.runtime.replay import EventReplay
from tests.component.runtime.fakes import InMemoryEventStore
from tests.support.factories import make_run

NOW = datetime(2026, 11, 28, 12, tzinfo=UTC)
CALL_ID = UUID(int=4_001)


async def replay_events(*, complete: bool = True):
    run = make_run()
    store = InMemoryEventStore()
    from repairpilot.runtime.event_journal import EventJournal

    ids = iter(UUID(int=4_100 + index) for index in range(1, 30))
    journal = EventJournal(
        run_id=run.id,
        event_store=store,
        clock=lambda: NOW,
        id_factory=lambda: next(ids),
    )
    await journal.append(
        EventType.ACTION_PARSED,
        ActionParsedPayload(
            step=1,
            action=ToolCallAction(
                tool_name="read_file",
                arguments={"path": "value.py", "end_line": 1},
                reason="inspect",
            ),
        ),
    )
    await journal.append(
        EventType.POLICY_DECIDED,
        PolicyDecidedPayload(
            tool_call_id=CALL_ID,
            tool_name="read_file",
            decision=PolicyDecision.ALLOW,
            reason_code="ALLOW",
        ),
    )
    await journal.append(
        EventType.TOOL_STARTED,
        ToolStartedPayload(
            tool_call_id=CALL_ID,
            tool_name="read_file",
            arguments_digest="a" * 64,
        ),
    )
    observation = Observation(
        status=ToolCallStatus.SUCCEEDED,
        summary="read value.py",
        structured_data={"path": "value.py"},
    )
    if complete:
        await journal.append(
            EventType.TOOL_FINISHED,
            ToolFinishedPayload(
                tool_call_id=CALL_ID,
                tool_name="read_file",
                observation=observation,
                duration_ms=1,
            ),
        )
        await journal.append(
            EventType.OBSERVATION_RECORDED,
            ObservationRecordedPayload(
                tool_call_id=CALL_ID,
                observation=observation,
            ),
        )
    checkpoint = Checkpoint(
        checkpoint_id=UUID(int=4_201),
        run_id=run.id,
        version=1,
        last_event_sequence=1,
        next_step=2,
        workspace_ref=run.workspace_ref,
        created_at=NOW,
    )
    events = await store.list_events(run.id, after_sequence=1)
    return checkpoint, events


def test_replay_keeps_observations_records_and_completed_tool_ids() -> None:
    import asyncio

    async def scenario() -> None:
        checkpoint, events = await replay_events()
        state = EventReplay().reconstruct(checkpoint, events, None)

        assert len(state.observations) == 1
        assert state.records[0].tool_name == "read_file"
        assert state.records[0].tool_call_id == CALL_ID
        assert state.completed_tool_call_ids == frozenset({CALL_ID})

    asyncio.run(scenario())


def test_replay_rejects_tool_started_without_terminal_event() -> None:
    import asyncio

    async def scenario() -> None:
        checkpoint, events = await replay_events(complete=False)
        with pytest.raises(CheckpointInvalid):
            EventReplay().reconstruct(checkpoint, events, None)

    asyncio.run(scenario())


def test_replay_reconstructs_approved_tool_from_original_action() -> None:
    import asyncio

    from repairpilot.runtime.event_journal import EventJournal

    async def scenario() -> None:
        run = make_run()
        store = InMemoryEventStore()
        ids = iter(UUID(int=4_300 + index) for index in range(1, 20))
        journal = EventJournal(
            run_id=run.id,
            event_store=store,
            clock=lambda: NOW,
            id_factory=lambda: next(ids),
        )
        original = ToolCallAction(
            tool_name="run_tests",
            arguments={"targets": ["tests/test_value.py"], "timeout_seconds": 120},
            reason="verify fix",
        )
        await journal.append(
            EventType.ACTION_PARSED,
            ActionParsedPayload(step=1, action=original),
        )
        await journal.append(
            EventType.POLICY_DECIDED,
            PolicyDecidedPayload(
                tool_call_id=CALL_ID,
                tool_name="run_tests",
                decision=PolicyDecision.ASK,
                reason_code="ASK",
            ),
        )
        request_id = UUID(int=4_302)
        await journal.append(
            EventType.APPROVAL_REQUESTED,
            ApprovalRequestedPayload(
                approval_request_id=request_id,
                tool_call_id=CALL_ID,
                tool_name="run_tests",
                arguments_digest=arguments_digest(original.arguments),
                arguments_preview={
                    "targets": ["tests/test_value.py"],
                    "timeout_seconds": 120,
                },
                reason="verify fix",
            ),
        )
        await journal.append(
            EventType.APPROVAL_GRANTED,
            ApprovalGrantedPayload(
                tool_call_id=CALL_ID,
                decision_reason="operator approved",
            ),
        )
        checkpoint = Checkpoint(
            checkpoint_id=UUID(int=4_301),
            run_id=run.id,
            version=1,
            last_event_sequence=1,
            next_step=1,
            workspace_ref=run.workspace_ref,
            created_at=NOW,
        )

        state = EventReplay().reconstruct(checkpoint, await store.list_events(run.id), None)

        assert state.pending_approval is not None
        assert state.pending_approval.request_id == request_id
        assert state.pending_approval.tool_call_id == CALL_ID
        assert state.pending_approval.action == original
        assert state.pending_approval.decision is ApprovalDecision.APPROVE
        assert state.pending_approval.decision_reason == "operator approved"

    asyncio.run(scenario())
