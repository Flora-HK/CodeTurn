import asyncio
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from uuid import UUID

from repairpilot.adapters.model.mock import ScriptedModelProvider
from repairpilot.domain.actions import (
    FinishAction,
    RequestApprovalAction,
    ToolCallAction,
)
from repairpilot.domain.enums import AcceptanceKind, RunStatus, ToolCallStatus
from repairpilot.domain.enums import TestStatus as RunTestStatus
from repairpilot.domain.errors import ErrorCode
from repairpilot.domain.events import AgentEvent
from repairpilot.domain.model import ModelRequest, ModelResponse
from repairpilot.domain.run import AgentRun
from repairpilot.domain.tooling import Observation
from repairpilot.runtime.loop import AgentLoop
from repairpilot.runtime.tooling import (
    CompletionValidation,
    CompletionValidator,
    ToolExecutionResult,
    ToolExecutor,
)
from tests.component.runtime.fakes import InMemoryEventStore
from tests.support.factories import make_run

NOW = datetime(2026, 11, 27, 12, tzinfo=UTC)


def response(action: FinishAction | ToolCallAction | RequestApprovalAction) -> ModelResponse:
    return ModelResponse(
        content=action.model_dump_json(),
        input_tokens=1,
        output_tokens=1,
    )


def incrementing_ids() -> Callable[[], UUID]:
    value = 0

    def next_id() -> UUID:
        nonlocal value
        value += 1
        return UUID(int=value)

    return next_id


async def verified(
    run: AgentRun,
    observations: tuple[Observation, ...],
) -> CompletionValidation:
    _ = run, observations
    return CompletionValidation(
        passed=True,
        summary="verified",
        acceptance_kind=AcceptanceKind.TESTED,
        test_status=RunTestStatus.PASSED,
    )


async def execute_tool(action: ToolCallAction) -> ToolExecutionResult:
    _ = action
    return ToolExecutionResult(
        observation=Observation(
            status=ToolCallStatus.SUCCEEDED,
            summary="tool succeeded",
        ),
        made_progress=True,
    )


async def run_case(
    responses: Sequence[ModelResponse],
    *,
    run: AgentRun | None = None,
    tool_executor: ToolExecutor = execute_tool,
    completion_validator: CompletionValidator = verified,
) -> tuple[AgentRun, tuple[AgentEvent, ...]]:
    store = InMemoryEventStore()
    loop = AgentLoop(
        provider=ScriptedModelProvider(responses),
        event_store=store,
        tool_executor=tool_executor,
        completion_validator=completion_validator,
        clock=lambda: NOW,
        id_factory=incrementing_ids(),
    )
    result = await loop.run(run or make_run())
    return result, await store.list_events(result.id)


def test_invalid_action_fails_without_tool_execution() -> None:
    async def scenario() -> None:
        executed: list[ToolCallAction] = []

        async def execute(action: ToolCallAction) -> ToolExecutionResult:
            executed.append(action)
            return await execute_tool(action)

        result, events = await run_case(
            (ModelResponse(content="not json", input_tokens=1, output_tokens=1),),
            tool_executor=execute,
        )
        assert result.status is RunStatus.FAILED
        assert result.failure_code is ErrorCode.ACTION_INVALID
        assert [event.type for event in events][-2:] == [
            "ACTION_REJECTED",
            "RUN_FAILED",
        ]
        assert executed == []

    asyncio.run(scenario())


def test_unverified_finish_does_not_complete() -> None:
    async def scenario() -> None:
        async def reject(
            run: AgentRun,
            observations: tuple[Observation, ...],
        ) -> CompletionValidation:
            _ = run, observations
            return CompletionValidation(
                passed=False,
                summary="tests missing",
                acceptance_kind=AcceptanceKind.TESTED,
                test_status=RunTestStatus.FAILED,
            )

        result, events = await run_case(
            (response(FinishAction(summary="done")),),
            completion_validator=reject,
        )
        assert result.status is RunStatus.FAILED
        assert result.failure_code is ErrorCode.COMPLETION_UNVERIFIED
        assert events[-1].type == "RUN_FAILED"

    asyncio.run(scenario())


def test_provider_exception_maps_to_model_error() -> None:
    class FailingProvider:
        name = "failing"
        model = "failing"

        async def generate(self, request: ModelRequest) -> ModelResponse:
            _ = request
            raise RuntimeError("provider secret must not be persisted")

    async def scenario() -> None:
        store = InMemoryEventStore()
        loop = AgentLoop(
            provider=FailingProvider(),
            event_store=store,
            tool_executor=execute_tool,
            completion_validator=verified,
            clock=lambda: NOW,
            id_factory=incrementing_ids(),
        )
        result = await loop.run(make_run())
        assert result.failure_code is ErrorCode.MODEL_ERROR
        events = await store.list_events(result.id)
        assert events[-1].type == "RUN_FAILED"
        assert "provider secret" not in events[-1].model_dump_json()

    asyncio.run(scenario())


def test_tool_executor_exception_maps_to_tool_failure() -> None:
    async def failing_tool(action: ToolCallAction) -> ToolExecutionResult:
        _ = action
        raise RuntimeError("tool secret must not be persisted")

    async def scenario() -> None:
        result, events = await run_case(
            (
                response(
                    ToolCallAction(
                        tool_name="read_file",
                        arguments={"path": "a.py"},
                        reason="inspect",
                    )
                ),
            ),
            tool_executor=failing_tool,
        )
        assert result.failure_code is ErrorCode.TOOL_EXECUTION_FAILED
        assert [event.type for event in events][-3:] == [
            "TOOL_FAILED",
            "OBSERVATION_RECORDED",
            "RUN_FAILED",
        ]
        assert "tool secret" not in events[-1].model_dump_json()

    asyncio.run(scenario())


def test_repeated_no_progress_reaches_no_progress_limit() -> None:
    async def no_progress_tool(action: ToolCallAction) -> ToolExecutionResult:
        _ = action
        return ToolExecutionResult(
            observation=Observation(
                status=ToolCallStatus.SUCCEEDED,
                summary="no change",
            ),
            made_progress=False,
        )

    async def scenario() -> None:
        result, events = await run_case(
            (
                response(
                    ToolCallAction(
                        tool_name="read_file",
                        arguments={"path": "a.py"},
                        reason="inspect",
                    )
                ),
            ),
            run=make_run(no_progress_limit=1),
            tool_executor=no_progress_tool,
        )
        assert result.failure_code is ErrorCode.NO_PROGRESS
        assert events[-1].type == "RUN_FAILED"

    asyncio.run(scenario())


def test_step_budget_exhaustion_stops_loop() -> None:
    async def scenario() -> None:
        result, events = await run_case(
            (response(FinishAction(summary="done")),),
            run=make_run(max_steps=1),
        )
        assert result.failure_code is ErrorCode.BUDGET_EXHAUSTED
        assert [event.type for event in events][-2:] == [
            "MODEL_RESPONDED",
            "RUN_FAILED",
        ]

    asyncio.run(scenario())


def test_request_approval_returns_waiting_run_without_executing_tool() -> None:
    async def scenario() -> None:
        executed: list[ToolCallAction] = []

        async def execute(action: ToolCallAction) -> ToolExecutionResult:
            executed.append(action)
            return await execute_tool(action)

        result, events = await run_case(
            (
                response(
                    RequestApprovalAction(
                        tool_name="run_tests",
                        arguments={"command": ["pytest", "-q"]},
                        reason="run tests",
                    )
                ),
            ),
            tool_executor=execute,
        )
        assert result.status is RunStatus.WAITING_APPROVAL
        assert result.pending_approval is not None
        assert events[-1].type == "APPROVAL_REQUESTED"
        assert executed == []

    asyncio.run(scenario())
