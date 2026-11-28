import asyncio
from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID

from repairpilot.adapters.model.mock import ScriptedModelProvider
from repairpilot.domain.actions import FinishAction, ToolCallAction
from repairpilot.domain.base import DomainModel
from repairpilot.domain.checkpoint import Checkpoint
from repairpilot.domain.enums import AcceptanceKind, RunStatus
from repairpilot.domain.enums import TestStatus as RunTestStatus
from repairpilot.domain.model import ModelResponse
from repairpilot.domain.run import AgentRun
from repairpilot.domain.tooling import Observation
from repairpilot.runtime.loop import AgentLoop
from repairpilot.runtime.tooling import CompletionValidation
from repairpilot.runtime.tools.registry import ToolRegistry
from repairpilot.runtime.tools.schemas import ReadFileResult, RunTestsResult
from tests.component.runtime.fakes import InMemoryEventStore
from tests.support.factories import make_run

NOW = datetime(2026, 11, 28, 12, tzinfo=UTC)


def incrementing_ids() -> Callable[[], UUID]:
    value = 0

    def next_id() -> UUID:
        nonlocal value
        value += 1
        return UUID(int=value)

    return next_id


def response(action: FinishAction | ToolCallAction) -> ModelResponse:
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


async def read_handler(arguments: DomainModel, run: AgentRun) -> DomainModel:
    _ = arguments, run
    return ReadFileResult(
        summary="read source",
        path="src/value.py",
        start_line=1,
        end_line=1,
        content="value",
        made_progress=True,
    )


def test_checkpoint_saved_after_run_started() -> None:
    async def scenario() -> None:
        saved: list[Checkpoint] = []

        async def writer(run: AgentRun, checkpoint: Checkpoint) -> None:
            _ = run
            saved.append(checkpoint)

        provider = ScriptedModelProvider((response(FinishAction(summary="done")),))
        store = InMemoryEventStore()
        loop = AgentLoop(
            provider=provider,
            event_store=store,
            tool_registry=ToolRegistry(handlers={}),
            completion_validator=verified,
            clock=lambda: NOW,
            id_factory=incrementing_ids(),
            checkpoint_writer=writer,
        )
        result = await loop.run(make_run())
        events = await store.list_events(result.id)

        assert saved[0].last_event_sequence == 2
        assert saved[0].version == 1
        assert saved[0].workspace_ref == result.workspace_ref
        assert "CHECKPOINT_SAVED" in [event.type for event in events]

    asyncio.run(scenario())


def test_checkpoint_saved_after_tool_observation() -> None:
    async def scenario() -> None:
        saved: list[Checkpoint] = []

        async def writer(run: AgentRun, checkpoint: Checkpoint) -> None:
            _ = run
            saved.append(checkpoint)

        provider = ScriptedModelProvider(
            (
                response(
                    ToolCallAction(
                        tool_name="read_file",
                        arguments={"path": "src/value.py", "end_line": 1},
                        reason="inspect",
                    )
                ),
                response(FinishAction(summary="done")),
            )
        )
        loop = AgentLoop(
            provider=provider,
            event_store=InMemoryEventStore(),
            tool_registry=ToolRegistry(handlers={"read_file": read_handler}),
            completion_validator=verified,
            clock=lambda: NOW,
            id_factory=incrementing_ids(),
            checkpoint_writer=writer,
        )
        result = await loop.run(make_run())

        assert result.status is RunStatus.COMPLETED
        assert len(saved[0].completed_tool_call_ids) == 0
        assert len(saved[1].completed_tool_call_ids) == 1

    asyncio.run(scenario())


def test_checkpoint_contains_last_test_status() -> None:
    async def scenario() -> None:
        saved: list[Checkpoint] = []

        async def writer(run: AgentRun, checkpoint: Checkpoint) -> None:
            _ = run
            saved.append(checkpoint)

        async def test_handler(arguments: DomainModel, run: AgentRun) -> DomainModel:
            _ = arguments, run
            return RunTestsResult(
                summary="1 failed",
                command=("pytest", "-q"),
                exit_code=1,
                timed_out=False,
                tests_passed=0,
                tests_failed=1,
                made_progress=True,
            )

        provider = ScriptedModelProvider(
            (
                response(ToolCallAction(tool_name="run_tests", arguments={}, reason="test")),
                response(FinishAction(summary="done")),
            )
        )
        loop = AgentLoop(
            provider=provider,
            event_store=InMemoryEventStore(),
            tool_registry=ToolRegistry(
                handlers={"run_tests": test_handler},
                auto_enabled_tools=frozenset({"run_tests"}),
            ),
            completion_validator=verified,
            clock=lambda: NOW,
            id_factory=incrementing_ids(),
            checkpoint_writer=writer,
        )
        await loop.run(make_run(max_steps=5))

        assert saved[-1].last_test_status is RunTestStatus.FAILED

    asyncio.run(scenario())


def test_without_checkpoint_writer_events_remain_unchanged() -> None:
    async def scenario() -> None:
        store = InMemoryEventStore()
        loop = AgentLoop(
            provider=ScriptedModelProvider((response(FinishAction(summary="done")),)),
            event_store=store,
            tool_registry=ToolRegistry(handlers={}),
            completion_validator=verified,
            clock=lambda: NOW,
            id_factory=incrementing_ids(),
        )
        result = await loop.run(make_run())
        events = await store.list_events(result.id)

        assert "CHECKPOINT_SAVED" not in [event.type for event in events]

    asyncio.run(scenario())
