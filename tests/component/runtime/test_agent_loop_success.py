import asyncio
from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID

from repairpilot.adapters.model.mock import ScriptedModelProvider
from repairpilot.domain.actions import FinishAction, ToolCallAction
from repairpilot.domain.base import DomainModel
from repairpilot.domain.enums import AcceptanceKind, RunStatus
from repairpilot.domain.enums import TestStatus as RunTestStatus
from repairpilot.domain.model import ModelResponse
from repairpilot.domain.run import AgentRun
from repairpilot.domain.tooling import Observation
from repairpilot.runtime.loop import AgentLoop
from repairpilot.runtime.tooling import CompletionValidation
from repairpilot.runtime.tools.registry import ToolRegistry
from repairpilot.runtime.tools.schemas import ApplyPatchResult, ReadFileResult
from tests.component.runtime.fakes import InMemoryEventStore
from tests.support.factories import make_run

BASE = datetime(2026, 11, 27, 12, tzinfo=UTC)


def fixed_clock() -> datetime:
    return BASE


def incrementing_ids() -> Callable[[], UUID]:
    value = 0

    def next_id() -> UUID:
        nonlocal value
        value += 1
        return UUID(int=value)

    return next_id


def test_tool_observation_reaches_next_request_and_finish_completes() -> None:
    async def scenario() -> None:
        responses = (
            ModelResponse(
                content=ToolCallAction(
                    tool_name="read_file",
                    arguments={"path": "src/example.py", "end_line": 1},
                    reason="inspect",
                ).model_dump_json(),
                input_tokens=10,
                output_tokens=5,
            ),
            ModelResponse(
                content=FinishAction(summary="fixed").model_dump_json(),
                input_tokens=10,
                output_tokens=5,
            ),
        )
        provider = ScriptedModelProvider(responses)
        store = InMemoryEventStore()
        executed: list[DomainModel] = []

        async def execute(arguments: DomainModel, run: AgentRun) -> DomainModel:
            _ = run
            executed.append(arguments)
            return ReadFileResult(
                summary="file read",
                path="src/example.py",
                start_line=1,
                end_line=1,
                content="content",
                made_progress=True,
            )

        async def validate(
            run: AgentRun,
            observations: tuple[Observation, ...],
        ) -> CompletionValidation:
            _ = run
            assert observations[-1].summary == "file read"
            return CompletionValidation(
                passed=True,
                summary="verified",
                acceptance_kind=AcceptanceKind.TESTED,
                test_status=RunTestStatus.PASSED,
            )

        loop = AgentLoop(
            provider=provider,
            event_store=store,
            tool_registry=ToolRegistry(handlers={"read_file": execute}),
            completion_validator=validate,
            clock=fixed_clock,
            id_factory=incrementing_ids(),
        )
        result = await loop.run(make_run())

        assert result.status is RunStatus.COMPLETED
        assert len(executed) == 1
        assert len(provider.requests) == 2
        assert "file read" in provider.requests[1].messages[-1].content
        assert '"tool_name":"read_file"' in provider.requests[1].messages[-1].content
        assert '"tool_call_id"' in provider.requests[1].messages[-1].content
        events = await store.list_events(result.id)
        assert [event.sequence for event in events] == list(range(1, len(events) + 1))
        assert [event.type for event in events] == [
            "RUN_CREATED",
            "RUN_STARTED",
            "MODEL_REQUESTED",
            "MODEL_RESPONDED",
            "ACTION_PARSED",
            "POLICY_DECIDED",
            "TOOL_STARTED",
            "TOOL_FINISHED",
            "OBSERVATION_RECORDED",
            "MODEL_REQUESTED",
            "MODEL_RESPONDED",
            "ACTION_PARSED",
            "RUN_COMPLETED",
        ]
        assert result.last_event_sequence == len(events)
        assert result.budget_usage.steps_completed == 2
        assert result.budget_usage.tool_calls_completed == 1

    asyncio.run(scenario())


def test_completed_run_uses_latest_patch_artifact() -> None:
    async def scenario() -> None:
        patch_artifact_id = UUID(int=7_701)
        responses = (
            ModelResponse(
                content=ToolCallAction(
                    tool_name="apply_patch",
                    arguments={"unified_diff": "diff --git a/a.py b/a.py\n"},
                    reason="fix",
                ).model_dump_json(),
                input_tokens=1,
                output_tokens=1,
            ),
            ModelResponse(
                content=FinishAction(summary="fixed").model_dump_json(),
                input_tokens=1,
                output_tokens=1,
            ),
        )
        store = InMemoryEventStore()

        async def execute(arguments: DomainModel, run: AgentRun) -> DomainModel:
            _ = arguments, run
            return ApplyPatchResult(
                summary="patched",
                made_progress=True,
                changed_paths=("a.py",),
                patch_sha256="a" * 64,
                bytes_applied=10,
                artifact_id=patch_artifact_id,
            )

        async def validate(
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

        loop = AgentLoop(
            provider=ScriptedModelProvider(responses),
            event_store=store,
            tool_registry=ToolRegistry(
                handlers={"apply_patch": execute},
                auto_enabled_tools=frozenset({"apply_patch"}),
            ),
            completion_validator=validate,
            clock=fixed_clock,
            id_factory=incrementing_ids(),
        )

        result = await loop.run(make_run())

        assert result.outcome is not None
        assert result.outcome.patch_artifact_id == patch_artifact_id

    asyncio.run(scenario())
