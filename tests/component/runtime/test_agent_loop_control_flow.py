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
from repairpilot.domain.base import DomainModel
from repairpilot.domain.enums import AcceptanceKind, RunStatus
from repairpilot.domain.enums import TestStatus as RunTestStatus
from repairpilot.domain.errors import ErrorCode, WorkspaceUnavailable
from repairpilot.domain.events import AgentEvent, ApprovalRequestedPayload
from repairpilot.domain.model import ModelRequest, ModelResponse
from repairpilot.domain.run import AgentRun
from repairpilot.domain.tooling import Observation
from repairpilot.runtime.loop import AgentLoop
from repairpilot.runtime.tooling import CompletionValidation, CompletionValidator
from repairpilot.runtime.tools.catalog import DEFAULT_TOOL_DEFINITIONS
from repairpilot.runtime.tools.registry import ToolHandler, ToolRegistry
from repairpilot.runtime.tools.schemas import ReadFileResult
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


async def execute_tool(arguments: DomainModel, run: AgentRun) -> DomainModel:
    _ = arguments, run
    return ReadFileResult(
        summary="tool succeeded",
        path="a.py",
        start_line=1,
        end_line=1,
        content="ok",
        made_progress=True,
    )


async def run_case(
    responses: Sequence[ModelResponse],
    *,
    run: AgentRun | None = None,
    tool_handler: ToolHandler = execute_tool,
    completion_validator: CompletionValidator = verified,
) -> tuple[AgentRun, tuple[AgentEvent, ...]]:
    store = InMemoryEventStore()
    loop = AgentLoop(
        provider=ScriptedModelProvider(responses),
        event_store=store,
        tool_registry=ToolRegistry(
            handlers={item.name: tool_handler for item in DEFAULT_TOOL_DEFINITIONS}
        ),
        completion_validator=completion_validator,
        clock=lambda: NOW,
        id_factory=incrementing_ids(),
    )
    result = await loop.run(run or make_run())
    return result, await store.list_events(result.id)


def test_invalid_action_fails_without_tool_execution() -> None:
    async def scenario() -> None:
        executed: list[DomainModel] = []

        async def execute(arguments: DomainModel, run: AgentRun) -> DomainModel:
            executed.append(arguments)
            return await execute_tool(arguments, run)

        result, events = await run_case(
            (ModelResponse(content="not json", input_tokens=1, output_tokens=1),),
            tool_handler=execute,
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
            tool_registry=ToolRegistry(handlers={}),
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
    async def failing_tool(arguments: DomainModel, run: AgentRun) -> DomainModel:
        _ = arguments, run
        raise RuntimeError("tool secret must not be persisted")

    async def scenario() -> None:
        result, events = await run_case(
            (
                response(
                    ToolCallAction(
                        tool_name="read_file",
                        arguments={"path": "a.py", "end_line": 1},
                        reason="inspect",
                    )
                ),
            ),
            tool_handler=failing_tool,
        )
        assert result.failure_code is ErrorCode.TOOL_EXECUTION_FAILED
        assert [event.type for event in events][-3:] == [
            "TOOL_FAILED",
            "OBSERVATION_RECORDED",
            "RUN_FAILED",
        ]
        assert "tool secret" not in events[-1].model_dump_json()

    asyncio.run(scenario())


def test_loop_records_original_tool_failure_code() -> None:
    async def unavailable_tool(arguments: DomainModel, run: AgentRun) -> DomainModel:
        _ = arguments, run
        raise WorkspaceUnavailable("workspace unavailable")

    async def scenario() -> None:
        result, events = await run_case(
            (
                response(
                    ToolCallAction(
                        tool_name="read_file",
                        arguments={"path": "a.py", "end_line": 1},
                        reason="inspect",
                    )
                ),
            ),
            tool_handler=unavailable_tool,
        )
        assert result.failure_code is ErrorCode.WORKSPACE_UNAVAILABLE
        tool_failed = next(event for event in events if event.type == "TOOL_FAILED")
        assert tool_failed.payload.error_code is ErrorCode.WORKSPACE_UNAVAILABLE

    asyncio.run(scenario())


def test_repeated_no_progress_reaches_no_progress_limit() -> None:
    async def no_progress_tool(arguments: DomainModel, run: AgentRun) -> DomainModel:
        _ = arguments, run
        return ReadFileResult(
            summary="no change",
            path="a.py",
            start_line=1,
            end_line=1,
            content="same",
            made_progress=False,
        )

    async def scenario() -> None:
        result, events = await run_case(
            (
                response(
                    ToolCallAction(
                        tool_name="read_file",
                        arguments={"path": "a.py", "end_line": 1},
                        reason="inspect",
                    )
                ),
            ),
            run=make_run(no_progress_limit=1),
            tool_handler=no_progress_tool,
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
        executed: list[DomainModel] = []

        async def execute(arguments: DomainModel, run: AgentRun) -> DomainModel:
            executed.append(arguments)
            return await execute_tool(arguments, run)

        result, events = await run_case(
            (
                response(
                    RequestApprovalAction(
                        tool_name="run_tests",
                        arguments={
                            "targets": ["tests/test_value.py"],
                            "timeout_seconds": 120,
                        },
                        reason="run tests",
                    )
                ),
            ),
            tool_handler=execute,
        )
        assert result.status is RunStatus.WAITING_APPROVAL
        assert result.pending_approval is not None
        assert result.pending_approval.arguments_preview == {
            "targets": ["tests/test_value.py"],
            "timeout_seconds": 120,
        }
        assert events[-1].type == "APPROVAL_REQUESTED"
        requested = events[-1].payload
        assert isinstance(requested, ApprovalRequestedPayload)
        assert requested.approval_request_id == result.pending_approval.request_id
        assert requested.arguments_preview == result.pending_approval.arguments_preview
        assert executed == []

    asyncio.run(scenario())


def test_invalid_explicit_approval_request_is_denied_and_loop_continues() -> None:
    async def scenario() -> None:
        result, events = await run_case(
            (
                response(
                    RequestApprovalAction(
                        tool_name="shell",
                        arguments={"command": "rm -rf /"},
                        reason="unsafe request",
                    )
                ),
                response(FinishAction(summary="tool request denied")),
            )
        )

        assert result.status is RunStatus.COMPLETED
        observations = [
            event.payload.observation for event in events if event.type == "OBSERVATION_RECORDED"
        ]
        assert observations[0].status.value == "DENIED"
        assert all(event.type != "APPROVAL_REQUESTED" for event in events)

    asyncio.run(scenario())
