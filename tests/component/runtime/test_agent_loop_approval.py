import asyncio
from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID

from repairpilot.adapters.model.mock import ScriptedModelProvider
from repairpilot.domain.actions import FinishAction, ToolCallAction
from repairpilot.domain.base import DomainModel
from repairpilot.domain.budgets import BudgetUsage
from repairpilot.domain.enums import (
    AcceptanceKind,
    ApprovalDecision,
    EventType,
    PolicyDecision,
    RunStatus,
)
from repairpilot.domain.enums import TestStatus as RunTestStatus
from repairpilot.domain.events import (
    ActionParsedPayload,
    ApprovalGrantedPayload,
    ApprovalRequestedPayload,
    EmptyPayload,
    PolicyDecidedPayload,
    RunCreatedPayload,
)
from repairpilot.domain.model import ModelResponse
from repairpilot.domain.run import AgentRun, transition_run
from repairpilot.domain.tooling import arguments_digest
from repairpilot.runtime.event_journal import EventJournal
from repairpilot.runtime.loop import AgentLoop
from repairpilot.runtime.loop_state import LoopState, PendingApprovalContinuation
from repairpilot.runtime.tooling import CompletionValidation
from repairpilot.runtime.tools.registry import ToolRegistry
from repairpilot.runtime.tools.schemas import RunTestsResult
from tests.component.runtime.fakes import InMemoryEventStore
from tests.support.factories import make_run

NOW = datetime(2026, 11, 29, 12, tzinfo=UTC)
CALL_ID = UUID(int=5_001)
REQUEST_ID = UUID(int=5_002)


def incrementing_ids() -> Callable[[], UUID]:
    value = 5_100

    def next_id() -> UUID:
        nonlocal value
        value += 1
        return UUID(int=value)

    return next_id


async def verified(
    run: AgentRun,
    observations: tuple[DomainModel, ...],
) -> CompletionValidation:
    _ = run, observations
    return CompletionValidation(
        passed=True,
        summary="verified",
        acceptance_kind=AcceptanceKind.NON_TEST,
        test_status=RunTestStatus.UNKNOWN,
    )


async def approval_case(
    decision: ApprovalDecision,
) -> tuple[AgentRun, InMemoryEventStore, LoopState, ToolCallAction]:
    run = make_run()
    store = InMemoryEventStore()
    journal = EventJournal(
        run_id=run.id,
        event_store=store,
        clock=lambda: NOW,
        id_factory=incrementing_ids(),
    )
    await journal.append(
        EventType.RUN_CREATED,
        RunCreatedPayload(spec=run.spec, budget=run.budget),
    )
    await journal.append(EventType.RUN_STARTED, EmptyPayload())
    action = ToolCallAction(
        tool_name="run_tests",
        arguments={"targets": ["tests/test_value.py"], "timeout_seconds": 120},
        reason="verify fix",
    )
    await journal.append(
        EventType.ACTION_PARSED,
        ActionParsedPayload(step=1, action=action),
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
    await journal.append(
        EventType.APPROVAL_REQUESTED,
        ApprovalRequestedPayload(
            approval_request_id=REQUEST_ID,
            tool_call_id=CALL_ID,
            tool_name="run_tests",
            arguments_digest=arguments_digest(action.arguments),
            arguments_preview={
                "targets": ["tests/test_value.py"],
                "timeout_seconds": 120,
            },
            reason="verify fix",
        ),
    )
    if decision is ApprovalDecision.APPROVE:
        await journal.append(
            EventType.APPROVAL_GRANTED,
            ApprovalGrantedPayload(
                tool_call_id=CALL_ID,
                decision_reason="operator approved",
            ),
        )
    running = transition_run(
        run,
        RunStatus.RUNNING,
        at=NOW,
        expected_version=run.version,
    ).model_copy(
        update={
            "last_event_sequence": journal.last_sequence,
            "budget_usage": BudgetUsage(steps_completed=1, input_tokens=1, output_tokens=1),
        }
    )
    state = LoopState(
        observations=(),
        records=(),
        context_summary=None,
        context_summary_artifact_id=None,
        completed_tool_call_ids=frozenset(),
        last_test_status=RunTestStatus.UNKNOWN,
        pending_approval=PendingApprovalContinuation(
            request_id=REQUEST_ID,
            tool_call_id=CALL_ID,
            action=action,
            decision=decision,
            decision_reason="operator approved"
            if decision is ApprovalDecision.APPROVE
            else "operator denied",
        ),
    )
    return running, store, state, action


def test_approved_tool_executes_once_then_loop_continues() -> None:
    async def scenario() -> None:
        running, store, state, _action = await approval_case(ApprovalDecision.APPROVE)
        calls: list[dict[str, object]] = []

        async def handler(arguments: DomainModel, run: AgentRun) -> DomainModel:
            _ = run
            calls.append(arguments.model_dump())
            return RunTestsResult(
                summary="1 passed",
                command=("python", "-m", "pytest", "tests/test_value.py"),
                exit_code=0,
                timed_out=False,
                tests_passed=1,
                tests_failed=0,
                made_progress=True,
            )

        loop = AgentLoop(
            provider=ScriptedModelProvider(
                (
                    ModelResponse(
                        content=FinishAction(summary="done").model_dump_json(),
                        input_tokens=1,
                        output_tokens=1,
                    ),
                )
            ),
            event_store=store,
            tool_registry=ToolRegistry(handlers={"run_tests": handler}),
            completion_validator=verified,
            clock=lambda: NOW,
            id_factory=incrementing_ids(),
        )

        result = await loop.resume_after_approval(running, state)
        events = await store.list_events(result.id)

        assert result.status is RunStatus.COMPLETED
        assert calls == [
            {
                "targets": ("tests/test_value.py",),
                "timeout_seconds": 120,
            }
        ]
        assert sum(event.type == "TOOL_STARTED" for event in events) == 1

    asyncio.run(scenario())


def test_denied_tool_is_not_executed_and_loop_continues() -> None:
    async def scenario() -> None:
        running, store, state, _ = await approval_case(ApprovalDecision.DENY)
        calls: list[DomainModel] = []

        async def handler(arguments: DomainModel, run: AgentRun) -> DomainModel:
            _ = run
            calls.append(arguments)
            raise AssertionError("denied tool must not execute")

        loop = AgentLoop(
            provider=ScriptedModelProvider(
                (
                    ModelResponse(
                        content=FinishAction(summary="request denied").model_dump_json(),
                        input_tokens=1,
                        output_tokens=1,
                    ),
                )
            ),
            event_store=store,
            tool_registry=ToolRegistry(handlers={"run_tests": handler}),
            completion_validator=verified,
            clock=lambda: NOW,
            id_factory=incrementing_ids(),
        )

        result = await loop.resume_after_approval(running, state)
        events = await store.list_events(result.id)

        assert result.status is RunStatus.COMPLETED
        assert calls == []
        observation = next(
            event.payload.observation for event in events if event.type == "OBSERVATION_RECORDED"
        )
        assert observation.status.value == "DENIED"

    asyncio.run(scenario())
