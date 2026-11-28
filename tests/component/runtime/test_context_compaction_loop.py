import asyncio
from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID

from repairpilot.adapters.model.mock import ScriptedModelProvider
from repairpilot.domain.actions import FinishAction, ToolCallAction
from repairpilot.domain.base import DomainModel
from repairpilot.domain.enums import AcceptanceKind, RunStatus
from repairpilot.domain.enums import TestStatus as RunTestStatus
from repairpilot.domain.errors import ErrorCode
from repairpilot.domain.events import (
    ContextCompactedPayload,
    ContextCompactionStartedPayload,
)
from repairpilot.domain.model import ModelResponse
from repairpilot.domain.run import AgentRun
from repairpilot.domain.tooling import Observation
from repairpilot.runtime.context_policy import (
    ContextCompactionConfig,
    ContextCompactionPolicy,
)
from repairpilot.runtime.loop import AgentLoop
from repairpilot.runtime.tooling import CompletionValidation
from repairpilot.runtime.tools.registry import ToolRegistry
from repairpilot.runtime.tools.schemas import ReadFileResult
from tests.component.runtime.fakes import InMemoryEventStore
from tests.support.factories import make_run

NOW = datetime(2026, 11, 27, 12, tzinfo=UTC)
SUMMARY_ARTIFACT_ID = UUID("00000000-0000-4000-8000-000000001101")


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
    _ = run
    path = str(getattr(arguments, "path", "file-0.py"))
    index = int(path.split("-")[-1].removesuffix(".py"))
    return ReadFileResult(
        summary=f"result {index}",
        path=f"file-{index}.py",
        start_line=1,
        end_line=1,
        content="value",
        made_progress=True,
    )


def tool_call(index: int) -> ToolCallAction:
    return ToolCallAction(
        tool_name="read_file",
        arguments={"path": f"file-{index}.py", "end_line": 1},
        reason="inspect",
    )


def compacting_policy() -> ContextCompactionPolicy:
    return ContextCompactionPolicy(
        ContextCompactionConfig(
            trigger_ratio=1.0,
            observation_ratio=1.0,
            keep_recent_records=2,
            min_compactible_records=1,
        )
    )


def test_large_context_compacts_before_model_request() -> None:
    async def scenario() -> None:
        written: list[str] = []

        async def writer(run: AgentRun, summary: str) -> UUID:
            _ = run
            written.append(summary)
            return SUMMARY_ARTIFACT_ID

        provider = ScriptedModelProvider(
            (
                response(tool_call(0)),
                response(tool_call(1)),
                response(tool_call(2)),
                response(FinishAction(summary="done")),
            )
        )
        store = InMemoryEventStore()
        loop = AgentLoop(
            provider=provider,
            event_store=store,
            tool_registry=ToolRegistry(handlers={"read_file": read_handler}),
            completion_validator=verified,
            clock=lambda: NOW,
            id_factory=incrementing_ids(),
            summary_writer=writer,
            compaction_policy=compacting_policy(),
        )
        result = await loop.run(make_run(max_steps=5, max_tool_calls=4))
        events = await store.list_events(result.id)

        assert result.status is RunStatus.COMPLETED
        assert len(provider.requests) == 4
        assert len(written) == 1
        compaction = [event for event in events if event.type.startswith("CONTEXT_")]
        assert [event.type for event in compaction] == [
            "CONTEXT_COMPACTION_STARTED",
            "CONTEXT_COMPACTED",
        ]
        started_payload = compaction[0].payload
        completed_payload = compaction[1].payload
        assert isinstance(started_payload, ContextCompactionStartedPayload)
        assert isinstance(completed_payload, ContextCompactedPayload)
        assert started_payload.reason == "record_limit"
        assert completed_payload.summary_artifact_id == SUMMARY_ARTIFACT_ID
        assert completed_payload.input_tokens_after > 0
        assert "Current context summary" in provider.requests[3].messages[-1].content
        assert "result 2" in provider.requests[3].messages[-1].content
        assert [event.sequence for event in events] == list(range(1, len(events) + 1))

    asyncio.run(scenario())


def test_compaction_events_are_ordered_before_next_model_request() -> None:
    async def scenario() -> None:
        async def writer(run: AgentRun, summary: str) -> UUID:
            _ = run, summary
            return SUMMARY_ARTIFACT_ID

        provider = ScriptedModelProvider(
            (
                response(tool_call(0)),
                response(tool_call(1)),
                response(tool_call(2)),
                response(FinishAction(summary="done")),
            )
        )
        store = InMemoryEventStore()
        loop = AgentLoop(
            provider=provider,
            event_store=store,
            tool_registry=ToolRegistry(handlers={"read_file": read_handler}),
            completion_validator=verified,
            clock=lambda: NOW,
            id_factory=incrementing_ids(),
            summary_writer=writer,
            compaction_policy=compacting_policy(),
        )
        result = await loop.run(make_run(max_steps=5, max_tool_calls=4))
        events = await store.list_events(result.id)

        types = [event.type for event in events]
        compacted_index = types.index("CONTEXT_COMPACTED")
        assert types[compacted_index + 1] == "MODEL_REQUESTED"

    asyncio.run(scenario())


def test_summary_writer_failure_fails_with_context_compaction_failed() -> None:
    async def scenario() -> None:
        async def writer(run: AgentRun, summary: str) -> UUID:
            _ = run, summary
            raise RuntimeError("artifact failed")

        provider = ScriptedModelProvider(
            (
                response(tool_call(0)),
                response(tool_call(1)),
                response(tool_call(2)),
            )
        )
        store = InMemoryEventStore()
        loop = AgentLoop(
            provider=provider,
            event_store=store,
            tool_registry=ToolRegistry(handlers={"read_file": read_handler}),
            completion_validator=verified,
            clock=lambda: NOW,
            id_factory=incrementing_ids(),
            summary_writer=writer,
            compaction_policy=compacting_policy(),
        )
        result = await loop.run(make_run())
        events = await store.list_events(result.id)

        assert result.status is RunStatus.FAILED
        assert result.failure_code is ErrorCode.CONTEXT_COMPACTION_FAILED
        assert [event.type for event in events][-2:] == [
            "CONTEXT_COMPACTION_STARTED",
            "RUN_FAILED",
        ]

    asyncio.run(scenario())


def test_compaction_without_writer_fails_before_provider_call() -> None:
    async def scenario() -> None:
        provider = ScriptedModelProvider(
            (
                response(tool_call(0)),
                response(tool_call(1)),
                response(tool_call(2)),
            )
        )
        loop = AgentLoop(
            provider=provider,
            event_store=InMemoryEventStore(),
            tool_registry=ToolRegistry(handlers={"read_file": read_handler}),
            completion_validator=verified,
            clock=lambda: NOW,
            id_factory=incrementing_ids(),
            compaction_policy=compacting_policy(),
        )
        result = await loop.run(make_run())

        assert result.failure_code is ErrorCode.CONTEXT_COMPACTION_FAILED
        assert len(provider.requests) == 3

    asyncio.run(scenario())


def test_context_over_budget_after_compaction_fails_before_provider_call() -> None:
    async def scenario() -> None:
        async def writer(run: AgentRun, summary: str) -> UUID:
            _ = run, summary
            return SUMMARY_ARTIFACT_ID

        provider = ScriptedModelProvider(
            (
                response(tool_call(0)),
                response(tool_call(1)),
                response(tool_call(2)),
            )
        )
        loop = AgentLoop(
            provider=provider,
            event_store=InMemoryEventStore(),
            tool_registry=ToolRegistry(handlers={"read_file": read_handler}),
            completion_validator=verified,
            clock=lambda: NOW,
            id_factory=incrementing_ids(),
            summary_writer=writer,
            compaction_policy=compacting_policy(),
        )
        result = await loop.run(make_run(max_input_tokens=600))

        assert result.failure_code is ErrorCode.BUDGET_EXHAUSTED
        assert len(provider.requests) == 3

    asyncio.run(scenario())


def test_below_threshold_context_does_not_emit_compaction_events() -> None:
    async def scenario() -> None:
        provider = ScriptedModelProvider(
            (
                response(tool_call(0)),
                response(FinishAction(summary="done")),
            )
        )
        store = InMemoryEventStore()
        loop = AgentLoop(
            provider=provider,
            event_store=store,
            tool_registry=ToolRegistry(handlers={"read_file": read_handler}),
            completion_validator=verified,
            clock=lambda: NOW,
            id_factory=incrementing_ids(),
        )
        result = await loop.run(make_run())
        events = await store.list_events(result.id)

        assert result.status is RunStatus.COMPLETED
        assert not any(event.type.startswith("CONTEXT_") for event in events)

    asyncio.run(scenario())


def test_denied_tool_record_keeps_call_identity() -> None:
    async def scenario() -> None:
        provider = ScriptedModelProvider(
            (
                response(
                    ToolCallAction(
                        tool_name="unknown",
                        arguments={},
                        reason="test",
                    )
                ),
                response(FinishAction(summary="done")),
            )
        )
        loop = AgentLoop(
            provider=provider,
            event_store=InMemoryEventStore(),
            tool_registry=ToolRegistry(handlers={}),
            completion_validator=verified,
            clock=lambda: NOW,
            id_factory=incrementing_ids(),
        )
        result = await loop.run(make_run())

        assert result.status is RunStatus.COMPLETED
        content = provider.requests[1].messages[-1].content
        assert '"tool_name":"unknown"' in content
        assert '"tool_call_id"' in content

    asyncio.run(scenario())
