import asyncio
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from uuid import UUID

from repairpilot.adapters.model.mock import ScriptedModelProvider
from repairpilot.domain.actions import FinishAction, ToolCallAction
from repairpilot.domain.base import DomainModel
from repairpilot.domain.enums import AcceptanceKind, RunStatus, ToolPermissionMode
from repairpilot.domain.enums import TestStatus as RunTestStatus
from repairpilot.domain.model import ModelResponse
from repairpilot.domain.run import AgentRun
from repairpilot.domain.tooling import Observation
from repairpilot.runtime.loop import AgentLoop
from repairpilot.runtime.tooling import CompletionValidation
from repairpilot.runtime.tools.catalog import DEFAULT_TOOL_DEFINITIONS
from repairpilot.runtime.tools.registry import ToolRegistry
from repairpilot.runtime.tools.schemas import ReadFileResult, RunTestsResult
from tests.component.runtime.fakes import InMemoryEventStore
from tests.support.factories import make_run

NOW = datetime(2026, 11, 27, 12, tzinfo=UTC)


def fixed_ids() -> Callable[[], UUID]:
    value = 0

    def next_id() -> UUID:
        nonlocal value
        value += 1
        return UUID(int=value)

    return next_id


def response(action: ToolCallAction | FinishAction) -> ModelResponse:
    return ModelResponse(content=action.model_dump_json(), input_tokens=1, output_tokens=1)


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


def test_allow_executes_handler_and_ask_pauses_before_handler() -> None:
    async def scenario() -> None:
        called: list[DomainModel] = []

        async def read_handler(arguments: DomainModel, run: AgentRun) -> DomainModel:
            _ = run
            called.append(arguments)
            return ReadFileResult(
                summary="file read",
                path="src/a.py",
                start_line=1,
                end_line=2,
                content="ok",
                made_progress=True,
            )

        registry = ToolRegistry(handlers={"read_file": read_handler})
        store = InMemoryEventStore()
        loop = AgentLoop(
            provider=ScriptedModelProvider(
                (
                    response(
                        ToolCallAction(
                            tool_name="read_file",
                            arguments={"path": "src/a.py", "end_line": 2},
                            reason="read",
                        )
                    ),
                    response(FinishAction(summary="done")),
                )
            ),
            event_store=store,
            tool_registry=registry,
            completion_validator=verified,
            clock=lambda: NOW,
            id_factory=fixed_ids(),
        )
        result = await loop.run(make_run())
        assert result.status is RunStatus.COMPLETED
        assert len(called) == 1

    asyncio.run(scenario())


def test_ask_policy_pauses_before_handler() -> None:
    async def scenario() -> None:
        called: list[DomainModel] = []

        async def patch_handler(arguments: DomainModel, run: AgentRun) -> DomainModel:
            _ = arguments, run
            called.append(arguments)
            raise AssertionError("ASK must not execute")

        store = InMemoryEventStore()
        loop = AgentLoop(
            provider=ScriptedModelProvider(
                (
                    response(
                        ToolCallAction(
                            tool_name="apply_patch",
                            arguments={"unified_diff": "--- a\n+++ b\n"},
                            reason="patch",
                        )
                    ),
                )
            ),
            event_store=store,
            tool_registry=ToolRegistry(handlers={"apply_patch": patch_handler}),
            completion_validator=verified,
            clock=lambda: NOW,
            id_factory=fixed_ids(),
        )
        result = await loop.run(make_run())
        events = await store.list_events(result.id)
        assert result.status is RunStatus.WAITING_APPROVAL
        assert result.pending_approval is not None
        assert events[-1].type == "APPROVAL_REQUESTED"
        assert called == []

    asyncio.run(scenario())


def test_unknown_tool_becomes_observation_and_loop_can_finish() -> None:
    async def scenario() -> None:
        store = InMemoryEventStore()
        loop = AgentLoop(
            provider=ScriptedModelProvider(
                (
                    response(
                        ToolCallAction(
                            tool_name="shell",
                            arguments={},
                            reason="bad",
                        )
                    ),
                    response(FinishAction(summary="recovered")),
                )
            ),
            event_store=store,
            tool_registry=ToolRegistry(handlers={}),
            completion_validator=verified,
            clock=lambda: NOW,
            id_factory=fixed_ids(),
        )
        result = await loop.run(make_run())
        events = await store.list_events(result.id)
        assert result.status is RunStatus.COMPLETED
        assert "TOOL_STARTED" not in [event.type for event in events]
        assert "OBSERVATION_RECORDED" in [event.type for event in events]

    asyncio.run(scenario())


def test_invalid_arguments_and_denied_tool_never_reach_handler() -> None:
    async def scenario() -> None:
        called: list[DomainModel] = []

        async def handler(arguments: DomainModel, run: AgentRun) -> DomainModel:
            _ = run
            called.append(arguments)
            raise AssertionError("denied tool must not execute")

        denied = replace(
            next(item for item in DEFAULT_TOOL_DEFINITIONS if item.name == "read_file"),
            permission_mode=ToolPermissionMode.DENY,
        )
        registry = ToolRegistry(
            handlers={"read_file": handler},
            definitions=(denied,),
        )
        store = InMemoryEventStore()
        loop = AgentLoop(
            provider=ScriptedModelProvider(
                (
                    response(
                        ToolCallAction(
                            tool_name="read_file",
                            arguments={"path": "src/a.py"},
                            reason="invalid",
                        )
                    ),
                    response(FinishAction(summary="recovered")),
                )
            ),
            event_store=store,
            tool_registry=registry,
            completion_validator=verified,
            clock=lambda: NOW,
            id_factory=fixed_ids(),
        )
        result = await loop.run(make_run())
        events = await store.list_events(result.id)
        assert result.status is RunStatus.COMPLETED
        assert called == []
        assert "TOOL_STARTED" not in [event.type for event in events]

    asyncio.run(scenario())


def test_trusted_auto_executes_tests_handler() -> None:
    async def scenario() -> None:
        called: list[DomainModel] = []

        async def handler(arguments: DomainModel, run: AgentRun) -> DomainModel:
            _ = run
            called.append(arguments)
            return RunTestsResult(
                summary="tests passed",
                command=("pytest",),
                exit_code=0,
                timed_out=False,
                tests_passed=1,
                tests_failed=0,
                made_progress=True,
            )

        store = InMemoryEventStore()
        loop = AgentLoop(
            provider=ScriptedModelProvider(
                (
                    response(
                        ToolCallAction(
                            tool_name="run_tests",
                            arguments={},
                            reason="test",
                        )
                    ),
                    response(FinishAction(summary="done")),
                )
            ),
            event_store=store,
            tool_registry=ToolRegistry(
                handlers={"run_tests": handler},
                auto_enabled_tools=frozenset({"run_tests"}),
            ),
            completion_validator=verified,
            clock=lambda: NOW,
            id_factory=fixed_ids(),
        )
        result = await loop.run(make_run())
        assert result.status is RunStatus.COMPLETED
        assert len(called) == 1

    asyncio.run(scenario())
