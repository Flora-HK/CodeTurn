import asyncio
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID

from codeturn.adapters.model.mock import ScriptedModelProvider
from codeturn.application.event_projection import InMemorySessionRepository
from codeturn.application.session_service import SessionService
from codeturn.domain.base import DomainModel
from codeturn.domain.budgets import TurnBudget
from codeturn.domain.enums import PolicyDecision, TurnStatus, WorkspaceState
from codeturn.domain.model import ModelRequest, ModelResponse
from codeturn.domain.tooling import ToolExecutionScope
from codeturn.domain.workspace import WorkspaceRef
from codeturn.runtime.tools.registry import DEFAULT_TOOL_DEFINITIONS, ToolRuntime
from codeturn.runtime.tools.schemas import (
    ApplyPatchResult,
    ReadFileResult,
    RunTestsResult,
)

NOW = datetime(2026, 12, 5, 10, tzinfo=UTC)


class Clock:
    def __init__(self) -> None:
        self.value = NOW

    def __call__(self) -> datetime:
        self.value += timedelta(microseconds=1)
        return self.value


def ids():
    value = 2000

    def next_id() -> UUID:
        nonlocal value
        value += 1
        return UUID(int=value)

    return next_id


class FakeWorkspaceRuntime:
    def __init__(self) -> None:
        self.ref = WorkspaceRef(
            workspace_id=UUID(int=2500),
            state=WorkspaceState.READY,
            base_commit="a" * 40,
            created_at=NOW,
        )

    async def create(self, spec):
        _ = spec
        return self.ref

    async def attach(self, workspace):
        return workspace

    async def destroy(self, workspace):
        _ = workspace

    async def commit(self, workspace):
        _ = workspace
        return "b" * 40


def call_tool(name: str, arguments: dict) -> ModelResponse:
    return ModelResponse(
        content=json.dumps(
            {
                "type": "CALL_TOOL",
                "schema_version": "codeturn-v1",
                "tool_name": name,
                "arguments": arguments,
                "reason": f"Use {name}",
            }
        ),
        input_tokens=2,
        output_tokens=2,
    )


def respond(content: str) -> ModelResponse:
    return ModelResponse(
        content=json.dumps(
            {
                "type": "RESPOND",
                "schema_version": "codeturn-v1",
                "content": content,
            }
        ),
        input_tokens=2,
        output_tokens=2,
    )


async def read_handler(arguments: DomainModel, scope: ToolExecutionScope):
    _ = scope
    assert arguments.path in {"example.py", "other.py"}
    return ReadFileResult(
        summary=f"read {arguments.path}",
        path=arguments.path,
        start_line=1,
        end_line=1,
        content="same",
        made_progress=True,
    )


class CountingReadHandler:
    def __init__(self) -> None:
        self.calls = 0

    async def __call__(
        self,
        arguments: DomainModel,
        scope: ToolExecutionScope,
    ) -> ReadFileResult:
        self.calls += 1
        return await read_handler(arguments, scope)


async def patch_handler(arguments: DomainModel, scope: ToolExecutionScope):
    _ = arguments, scope
    return ApplyPatchResult(
        summary="patch applied",
        changed_paths=("example.py",),
        patch_sha256="c" * 64,
        bytes_applied=1,
        made_progress=True,
    )


async def run_tests_handler(arguments: DomainModel, scope: ToolExecutionScope):
    _ = arguments, scope
    return RunTestsResult(
        summary="tests passed",
        command=("python", "-m", "pytest", "-q"),
        exit_code=0,
        timed_out=False,
        tests_passed=1,
        tests_failed=0,
        made_progress=True,
    )


def service_for(
    provider,
    *,
    allow_patch: bool = False,
    allow_tests: bool = False,
    read_tool=None,
) -> SessionService:
    definitions = DEFAULT_TOOL_DEFINITIONS
    if allow_patch:
        definitions = tuple(
            replace(definition, decision=PolicyDecision.ALLOW)
            if definition.name == "apply_patch"
            else definition
            for definition in definitions
        )
    if allow_tests:
        definitions = tuple(
            replace(definition, decision=PolicyDecision.ALLOW)
            if definition.name == "run_tests"
            else definition
            for definition in definitions
        )
    return SessionService(
        repository=InMemorySessionRepository(),
        provider=provider,
        clock=Clock(),
        id_factory=ids(),
        workspace_runtime=FakeWorkspaceRuntime(),
        tool_runtime=ToolRuntime(
            handlers={
                "read_file": read_tool or read_handler,
                "apply_patch": patch_handler,
                "run_tests": run_tests_handler,
            },
            definitions=definitions,
        ),
        run_scheduled_turns=True,
    )


async def run_turn(service: SessionService, budget: TurnBudget):
    session = await service.create_session(
        mode="PROJECT",
        title="Limits",
        repository_ref="local:demo",
        test_command=("python", "-m", "pytest", "-q"),
        idempotency_key=f"create-limits-{UUID(int=budget.max_steps).hex}-0001",
    )
    sent = await service.send_message(
        session.id,
        content="exercise limits",
        expected_session_version=session.version,
        idempotency_key=f"send-limits-{UUID(int=budget.max_steps).hex}-0001",
        budget=budget,
    )
    await service.wait_for_idle()
    return service, session, sent.turn.id


def test_max_steps_stops_before_starting_a_model_step_beyond_limit() -> None:
    async def scenario() -> None:
        provider = ScriptedModelProvider(
            (
                call_tool("read_file", {"path": "example.py"}),
                call_tool("read_file", {"path": "example.py"}),
                call_tool("read_file", {"path": "example.py"}),
            )
        )
        service = service_for(provider)
        service, session, turn_id = await run_turn(
            service,
            TurnBudget(max_steps=2),
        )
        turn = await service.get_turn(turn_id)
        events = await service.list_events(session.id)

        assert turn.status is TurnStatus.FAILED
        assert turn.failure_code == "BUDGET_EXHAUSTED"
        assert sum(event.type.value == "MODEL_REQUESTED" for event in events) == 2
        assert sum(event.type.value == "TOOL_STARTED" for event in events) == 1
        assert sum(
            event.type.value == "TOOL_INTENT_DEDUPLICATED" for event in events
        ) == 1
        failure = next(event for event in events if event.type.value == "TURN_FAILED")
        assert failure.payload["budget_kind"] == "STEPS"
        assert failure.step_id is not None

    asyncio.run(scenario())


def test_tool_call_limit_stops_before_second_tool_starts() -> None:
    async def scenario() -> None:
        provider = ScriptedModelProvider(
            (
                call_tool("read_file", {"path": "example.py"}),
                call_tool(
                    "read_file",
                    {"path": "other.py", "start_line": 2, "end_line": 2},
                ),
                respond("unreachable"),
            )
        )
        service = service_for(provider)
        service, session, turn_id = await run_turn(
            service,
            TurnBudget(max_tool_calls=1),
        )
        turn = await service.get_turn(turn_id)
        events = await service.list_events(session.id)

        assert turn.status is TurnStatus.FAILED
        assert sum(event.type.value == "TOOL_STARTED" for event in events) == 1
        failure = next(event for event in events if event.type.value == "TURN_FAILED")
        assert failure.payload["budget_kind"] == "TOOL_CALLS"
        assert failure.step_id is not None

    asyncio.run(scenario())


def test_cost_limit_stops_before_tool_side_effect() -> None:
    async def scenario() -> None:
        expensive = call_tool("read_file", {"path": "example.py"}).model_copy(
            update={"cost_usd": Decimal("0.06")}
        )
        provider = ScriptedModelProvider((expensive,))
        service = service_for(provider)
        service, session, turn_id = await run_turn(
            service,
            TurnBudget(max_cost_usd=Decimal("0.05")),
        )
        turn = await service.get_turn(turn_id)
        events = await service.list_events(session.id)

        assert turn.status is TurnStatus.FAILED
        assert sum(event.type.value == "TOOL_STARTED" for event in events) == 0
        failure = next(event for event in events if event.type.value == "TURN_FAILED")
        assert failure.payload["budget_kind"] == "COST_USD"
        assert failure.step_id is not None

    asyncio.run(scenario())


def test_no_progress_stops_after_identical_read_evidence() -> None:
    async def scenario() -> None:
        call = call_tool("read_file", {"path": "example.py"})
        provider = ScriptedModelProvider((call, call, call, call, respond("unreachable")))
        counter = CountingReadHandler()
        service = service_for(provider, read_tool=counter)
        service, session, turn_id = await run_turn(
            service,
            TurnBudget(max_steps=6, no_progress_limit=2),
        )
        turn = await service.get_turn(turn_id)
        events = await service.list_events(session.id)

        assert turn.status is TurnStatus.FAILED
        assert turn.failure_code == "NO_PROGRESS"
        assert counter.calls == 1
        assert sum(event.type.value == "TOOL_STARTED" for event in events) == 1
        assert sum(event.type.value == "TOOL_INTENT_DEDUPLICATED" for event in events) == 2
        assert sum(event.type.value == "PROGRESS_GATE_TRIGGERED" for event in events) == 1
        duplicate_observations = [
            event.payload["observation"]
            for event in events
            if event.type.value == "OBSERVATION_RECORDED"
            and event.payload["observation"]["structured_data"].get("status")
            == "DUPLICATE_REUSED"
        ]
        assert len(duplicate_observations) == 2
        assert all(
            observation["structured_data"]["existing_evidence_id"]
            for observation in duplicate_observations
        )
        assert turn.budget_usage.tool_calls_completed == 1
        duplicate_payload = next(
            payload
            for payload in (
                json.loads(message.content or "{}")
                for message in provider.requests[2].messages
                if message.role.value == "tool"
            )
            if payload.get("model_view", {}).get("status") == "DUPLICATE_REUSED"
        )
        assert "same" in duplicate_payload["model_view"]["content"]
        assert provider.requests[-1].tools == ()
        failure = next(event for event in events if event.type.value == "TURN_FAILED")
        assert failure.step_id is not None

    asyncio.run(scenario())


def test_progress_gate_allows_direct_answer_without_tools() -> None:
    async def scenario() -> None:
        call = call_tool("read_file", {"path": "example.py"})
        provider = ScriptedModelProvider((call, call, respond("answered from evidence")))
        counter = CountingReadHandler()
        service = service_for(provider, read_tool=counter)
        service, session, turn_id = await run_turn(
            service,
            TurnBudget(max_steps=5, no_progress_limit=1),
        )
        turn = await service.get_turn(turn_id)
        events = await service.list_events(session.id)

        assert turn.status is TurnStatus.COMPLETED
        assert counter.calls == 1
        assert sum(event.type.value == "PROGRESS_GATE_TRIGGERED" for event in events) == 1
        assert provider.requests[-1].tools == ()
        assert (
            "已有调查不能产生新证据"
            in (provider.requests[-1].messages[0].content or "")
        )

    asyncio.run(scenario())


def test_read_after_successful_write_is_not_no_progress() -> None:
    async def scenario() -> None:
        provider = ScriptedModelProvider(
            (
                call_tool("read_file", {"path": "example.py"}),
                call_tool(
                    "apply_patch",
                    {"unified_diff": "--- a/example.py\n+++ b/example.py\n"},
                ),
                call_tool("read_file", {"path": "example.py"}),
                respond("completed after write"),
            )
        )
        service = service_for(provider, allow_patch=True)
        service, _, turn_id = await run_turn(
            service,
            TurnBudget(max_steps=5, no_progress_limit=2),
        )
        turn = await service.get_turn(turn_id)

        assert turn.status is TurnStatus.COMPLETED

    asyncio.run(scenario())


def test_tests_pass_then_repeated_reads_close_tool_access() -> None:
    async def scenario() -> None:
        provider = ScriptedModelProvider(
            (
                call_tool(
                    "apply_patch",
                    {"unified_diff": "--- a/example.py\n+++ b/example.py\n"},
                ),
                call_tool("run_tests", {}),
                call_tool("read_file", {"path": "example.py"}),
                call_tool("read_file", {"path": "other.py"}),
                respond("implementation and tests are complete"),
            )
        )
        service = service_for(
            provider,
            allow_patch=True,
            allow_tests=True,
        )
        service, session, turn_id = await run_turn(
            service,
            TurnBudget(max_steps=8, no_progress_limit=2),
        )
        turn = await service.get_turn(turn_id)
        events = await service.list_events(session.id)

        assert turn.status is TurnStatus.COMPLETED
        gate = next(
            event
            for event in events
            if event.type.value == "PROGRESS_GATE_TRIGGERED"
        )
        assert gate.payload["reason"] == "tests_passed_read_only_streak"
        assert provider.requests[-1].tools == ()

    asyncio.run(scenario())


class BlockingProvider:
    name = "blocking"
    model = "blocking"

    async def decide(self, request: ModelRequest) -> ModelResponse:
        _ = request
        await asyncio.Event().wait()
        raise AssertionError("unreachable")


def test_wall_time_limit_interrupts_blocked_model_call() -> None:
    async def scenario() -> None:
        service = service_for(BlockingProvider())
        service, session, turn_id = await run_turn(
            service,
            TurnBudget(max_wall_time_seconds=1),
        )
        turn = await service.get_turn(turn_id)
        events = await service.list_events(session.id)

        assert turn.status is TurnStatus.FAILED
        assert turn.failure_code == "BUDGET_EXHAUSTED"
        failure = next(event for event in events if event.type.value == "TURN_FAILED")
        assert failure.payload["budget_kind"] == "WALL_TIME"
        assert failure.step_id is not None

    asyncio.run(scenario())
