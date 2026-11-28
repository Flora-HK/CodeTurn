import asyncio
from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID

from repairpilot.adapters.model.mock import ScriptedModelProvider
from repairpilot.domain.actions import ToolCallAction
from repairpilot.domain.base import DomainModel
from repairpilot.domain.checkpoint import Checkpoint
from repairpilot.domain.enums import AcceptanceKind, RunStatus
from repairpilot.domain.enums import TestStatus as RunTestStatus
from repairpilot.domain.model import ModelRequest, ModelResponse
from repairpilot.domain.run import AgentRun
from repairpilot.domain.tooling import Observation
from repairpilot.runtime.cancellation import CancellationSignal
from repairpilot.runtime.loop import AgentLoop
from repairpilot.runtime.tooling import CompletionValidation
from repairpilot.runtime.tools.registry import ToolRegistry
from repairpilot.runtime.tools.schemas import ReadFileResult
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


async def verified(
    run: AgentRun,
    observations: tuple[Observation, ...],
) -> CompletionValidation:
    _ = run, observations
    return CompletionValidation(
        passed=True,
        summary="verified",
        acceptance_kind=AcceptanceKind.NON_TEST,
        test_status=RunTestStatus.UNKNOWN,
    )


async def execute_read(arguments: DomainModel, run: AgentRun) -> DomainModel:
    _ = arguments, run
    return ReadFileResult(
        summary="read",
        path="a.py",
        start_line=1,
        end_line=1,
        content="value = 1\n",
        made_progress=True,
    )


def test_request_preserves_first_nonempty_reason() -> None:
    signal = CancellationSignal()

    signal.request("user_requested")
    signal.request("different_reason")

    assert signal.requested is True
    assert signal.reason == "user_requested"


def test_requested_cancellation_stops_before_provider_call() -> None:
    async def scenario() -> None:
        signal = CancellationSignal()
        signal.request("user_requested")
        store = InMemoryEventStore()
        provider = ScriptedModelProvider(())
        checkpoints: list[Checkpoint] = []

        async def save_checkpoint(run: AgentRun, checkpoint: Checkpoint) -> None:
            _ = run
            checkpoints.append(checkpoint)

        loop = AgentLoop(
            provider=provider,
            event_store=store,
            tool_registry=ToolRegistry(handlers={}),
            completion_validator=verified,
            clock=lambda: NOW,
            id_factory=incrementing_ids(),
            cancellation=signal,
            checkpoint_writer=save_checkpoint,
        )

        result = await loop.run(make_run())
        events = await store.list_events(result.id)

        assert result.status is RunStatus.CANCELLED
        assert [event.type for event in events][-1] == "RUN_CANCELLED"
        assert [event.type for event in events].count("RUN_CANCELLED") == 1
        assert "MODEL_REQUESTED" not in [event.type for event in events]
        assert len(checkpoints) == 2
        assert [event.type for event in events][-2:] == [
            "CHECKPOINT_SAVED",
            "RUN_CANCELLED",
        ]

    asyncio.run(scenario())


def test_cancel_during_provider_prevents_tool_execution() -> None:
    async def scenario() -> None:
        signal = CancellationSignal()
        executed: list[DomainModel] = []

        class CancellingProvider:
            name = "cancelling"
            model = "cancelling"

            async def generate(self, request: ModelRequest) -> ModelResponse:
                _ = request
                signal.request("user_requested")
                return ModelResponse(
                    content=ToolCallAction(
                        tool_name="read_file",
                        arguments={"path": "a.py", "end_line": 1},
                        reason="inspect",
                    ).model_dump_json(),
                    input_tokens=1,
                    output_tokens=1,
                )

        async def execute(arguments: DomainModel, run: AgentRun) -> DomainModel:
            executed.append(arguments)
            return await execute_read(arguments, run)

        store = InMemoryEventStore()
        loop = AgentLoop(
            provider=CancellingProvider(),
            event_store=store,
            tool_registry=ToolRegistry(handlers={"read_file": execute}),
            completion_validator=verified,
            clock=lambda: NOW,
            id_factory=incrementing_ids(),
            cancellation=signal,
        )

        result = await loop.run(make_run())
        events = await store.list_events(result.id)
        event_types = [event.type for event in events]

        assert result.status is RunStatus.CANCELLED
        assert executed == []
        assert event_types[-2:] == ["MODEL_RESPONDED", "RUN_CANCELLED"]
        assert "TOOL_STARTED" not in event_types

    asyncio.run(scenario())
