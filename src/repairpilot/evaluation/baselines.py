import time
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal
from uuid import UUID

from repairpilot.adapters.sandbox.policy import TestCommandPolicy
from repairpilot.adapters.tools.files import WorkspaceReadHandlers
from repairpilot.adapters.tools.git import WorkspaceGitHandlers
from repairpilot.adapters.tools.tests import WorkspaceTestHandlers
from repairpilot.adapters.workspace.handles import WorkspaceHandleStore
from repairpilot.adapters.workspace.local_workspace import LocalWorkspaceProvider
from repairpilot.domain.actions import ToolCallAction
from repairpilot.domain.checkpoint import Checkpoint
from repairpilot.domain.enums import (
    AcceptanceKind,
    EventType,
    MessageRole,
    RunStatus,
    TestStatus,
)
from repairpilot.domain.events import (
    ActionParsedEvent,
    AgentEvent,
    ModelRespondedEvent,
    ObservationRecordedEvent,
    PolicyDecidedEvent,
    ToolFailedEvent,
)
from repairpilot.domain.model import ModelMessage, ModelRequest
from repairpilot.domain.run import AgentRun
from repairpilot.domain.tooling import Observation
from repairpilot.domain.workspace import WorkspaceRef
from repairpilot.evaluation.fixtures import PreparedFixture
from repairpilot.ports.artifact_store import ArtifactStore
from repairpilot.ports.model_provider import ModelProvider
from repairpilot.ports.sandbox import SandboxProvider
from repairpilot.runtime.action_parser import ActionParser
from repairpilot.runtime.loop import AgentLoop
from repairpilot.runtime.tooling import CompletionValidation
from repairpilot.runtime.tools.registry import ToolRegistry
from repairpilot.runtime.tools.schemas import ApplyPatchArguments, RunTestsArguments


@dataclass(frozen=True, slots=True)
class EvaluationWorkspace:
    fixture: PreparedFixture
    handles: WorkspaceHandleStore
    runtime: LocalWorkspaceProvider
    workspace: WorkspaceRef
    sandbox: SandboxProvider
    artifacts: ArtifactStore
    run: AgentRun


@dataclass(frozen=True, slots=True)
class BaselineResult:
    task_id: str
    baseline: Literal["b0", "b1", "b2"]
    status: RunStatus
    test_passed: bool
    patch_applied: bool
    changed_files_correct: bool
    failure_category: str | None
    patch_artifact_id: UUID | None
    model_calls: int
    tool_calls: int
    input_tokens: int
    output_tokens: int
    cost_usd: Decimal | None
    duration_ms: int
    oracle: bool
    provider_name: str | None = None
    model_name: str | None = None
    failure_code: str | None = None
    trace: tuple[str, ...] = ()


async def run_b0(workspace: EvaluationWorkspace) -> BaselineResult:
    started = time.monotonic()
    patch = workspace.fixture.reference_patch.read_bytes()
    applied = await _apply_patch(workspace, patch)
    if applied.failure_category is not None:
        return _failed(workspace, "b0", started, applied.failure_category, oracle=True)
    tests = await _run_tests(workspace)
    return _result(
        workspace,
        "b0",
        started,
        patch_result=applied,
        test_exit_code=tests,
        model_calls=0,
        input_tokens=0,
        output_tokens=0,
        cost_usd=None,
        oracle=True,
        provider_name=None,
        model_name=None,
    )


async def run_b1(
    workspace: EvaluationWorkspace,
    provider: ModelProvider,
) -> BaselineResult:
    started = time.monotonic()
    request = _single_prompt_request(workspace)
    try:
        response = await provider.generate(request)
        action = ActionParser().parse(response)
    except Exception:
        return _failed(
            workspace,
            "b1",
            started,
            "PROVIDER_ERROR",
            oracle=False,
            model_calls=1,
        )
    if not isinstance(action, ToolCallAction) or action.tool_name != "apply_patch":
        return _failed(
            workspace,
            "b1",
            started,
            "MODEL_PLANNING",
            oracle=False,
            model_calls=1,
        )
    try:
        patch = ApplyPatchArguments.model_validate(action.arguments)
    except Exception:
        return _failed(
            workspace,
            "b1",
            started,
            "TOOL_ARGUMENT",
            oracle=False,
            model_calls=1,
        )
    applied = await _apply_patch(workspace, patch.unified_diff.encode("utf-8"))
    if applied.failure_category is not None:
        return _failed(
            workspace,
            "b1",
            started,
            applied.failure_category,
            oracle=False,
            model_calls=1,
            tokens=(response.input_tokens, response.output_tokens, response.cost_usd),
            model_name=response.model or _provider_value(provider, "model", "unknown"),
        )
    tests = await _run_tests(workspace)
    return _result(
        workspace,
        "b1",
        started,
        patch_result=applied,
        test_exit_code=tests,
        model_calls=1,
        input_tokens=response.input_tokens,
        output_tokens=response.output_tokens,
        cost_usd=response.cost_usd,
        oracle=False,
        provider_name=_provider_value(provider, "name", "provider"),
        model_name=response.model or _provider_value(provider, "model", "unknown"),
    )


async def run_b2(
    workspace: EvaluationWorkspace,
    provider: ModelProvider,
) -> BaselineResult:
    started = time.monotonic()
    event_store = _MemoryEventStore()
    tool_registry = ToolRegistry(
        handlers={
            "list_files": WorkspaceReadHandlers(workspace.handles).list_files,
            "search_code": WorkspaceReadHandlers(workspace.handles).search_code,
            "read_file": WorkspaceReadHandlers(workspace.handles).read_file,
            "apply_patch": WorkspaceGitHandlers(
                workspace.handles,
                workspace.artifacts,
            ).apply_patch,
            "run_tests": WorkspaceTestHandlers(
                sandbox=workspace.sandbox,
                policy=TestCommandPolicy(),
            ).run_tests,
            "git_diff": WorkspaceGitHandlers(
                workspace.handles,
                workspace.artifacts,
            ).git_diff,
        },
        auto_enabled_tools=frozenset({"apply_patch", "run_tests"}),
    )
    id_value = 10_000

    def next_id() -> UUID:
        nonlocal id_value
        id_value += 1
        return UUID(int=id_value)

    loop = AgentLoop(
        provider=provider,
        event_store=event_store,
        tool_registry=tool_registry,
        completion_validator=_validate_completion,
        clock=lambda: workspace.run.created_at,
        id_factory=next_id,
    )
    result = await loop.run(workspace.run)
    observations = tuple(
        event.payload.observation
        for event in event_store.events
        if isinstance(event, ObservationRecordedEvent)
    )
    patch_observation = next(
        (
            item
            for item in reversed(observations)
            if isinstance(item.structured_data.get("artifact_id"), str)
        ),
        None,
    )
    test_observation = next(
        (
            item
            for item in reversed(observations)
            if isinstance(item.structured_data.get("exit_code"), int)
        ),
        None,
    )
    patch_id = (
        UUID(str(patch_observation.structured_data["artifact_id"]))
        if patch_observation is not None
        else None
    )
    raw_changed_paths = (
        patch_observation.structured_data.get("changed_paths", [])
        if patch_observation is not None
        else []
    )
    changed_paths = (
        tuple(str(item) for item in raw_changed_paths)
        if isinstance(raw_changed_paths, list)
        else ()
    )
    raw_exit_code = (
        test_observation.structured_data.get("exit_code") if test_observation is not None else 1
    )
    test_exit = raw_exit_code if isinstance(raw_exit_code, int) else 1
    passed = result.status is RunStatus.COMPLETED and test_exit == 0
    changed_correct = set(changed_paths).issubset(set(workspace.fixture.task.allowed_paths))
    model_costs = tuple(
        event.payload.cost_usd
        for event in event_store.events
        if isinstance(event, ModelRespondedEvent)
    )
    cost_usd = (
        sum((cost for cost in model_costs if cost is not None), Decimal("0"))
        if model_costs and all(cost is not None for cost in model_costs)
        else None
    )
    return BaselineResult(
        task_id=workspace.fixture.task.id,
        baseline="b2",
        status=RunStatus.COMPLETED if passed and changed_correct else RunStatus.FAILED,
        test_passed=test_exit == 0,
        patch_applied=patch_id is not None,
        changed_files_correct=changed_correct,
        failure_category=(
            None
            if passed and changed_correct
            else _failure_category(result.failure_code.value if result.failure_code else None)
        ),
        patch_artifact_id=result.outcome.patch_artifact_id if result.outcome else patch_id,
        model_calls=sum(
            event.type == EventType.MODEL_RESPONDED.value for event in event_store.events
        ),
        tool_calls=result.tool_call_count,
        input_tokens=result.budget_usage.input_tokens,
        output_tokens=result.budget_usage.output_tokens,
        cost_usd=cost_usd,
        duration_ms=max(int((time.monotonic() - started) * 1_000), 0),
        oracle=False,
        provider_name=_provider_value(provider, "name", "provider"),
        model_name=_provider_value(provider, "model", "unknown"),
        failure_code=result.failure_code.value if result.failure_code else None,
        trace=_event_trace(event_store.events),
    )


@dataclass(frozen=True, slots=True)
class _PatchOutcome:
    artifact_id: UUID | None
    changed_paths: tuple[str, ...]
    failure_category: str | None = None


async def _apply_patch(
    workspace: EvaluationWorkspace,
    content: bytes,
) -> _PatchOutcome:
    try:
        text = content.decode("utf-8")
        if not text.endswith("\n"):
            text += "\n"
        result = await WorkspaceGitHandlers(
            workspace.handles,
            workspace.artifacts,
        ).apply_patch(
            ApplyPatchArguments(unified_diff=text),
            workspace.run,
        )
    except Exception:
        return _PatchOutcome(None, (), "PATCH_INVALID")
    return _PatchOutcome(result.artifact_id, result.changed_paths)


async def _run_tests(workspace: EvaluationWorkspace) -> int:
    result = await WorkspaceTestHandlers(
        sandbox=workspace.sandbox,
        policy=TestCommandPolicy(),
    ).run_tests(RunTestsArguments(), workspace.run)
    return result.exit_code


def _single_prompt_request(workspace: EvaluationWorkspace) -> ModelRequest:
    sections = [f"Task: {workspace.fixture.task.task}"]
    for path in sorted(workspace.fixture.source.rglob("*")):
        if not path.is_file() or ".git" in path.parts:
            continue
        sections.append(
            f"File {path.relative_to(workspace.fixture.source).as_posix()}:\n"
            f"{path.read_text(encoding='utf-8', errors='replace')}"
        )
    content = "\n\n".join(sections)
    return ModelRequest(
        messages=(
            ModelMessage(
                role=MessageRole.SYSTEM,
                content=(
                    "Return exactly one agent-protocol-v1 TOOL_CALL action using "
                    "apply_patch. Do not return prose or Markdown."
                ),
            ),
            ModelMessage(role=MessageRole.USER, content=content[:180_000]),
        ),
        max_output_tokens=workspace.fixture.task.budget.max_output_tokens,
        temperature=0.0,
    )


def _result(
    workspace: EvaluationWorkspace,
    baseline: Literal["b0", "b1"],
    started: float,
    *,
    patch_result: _PatchOutcome,
    test_exit_code: int,
    model_calls: int,
    input_tokens: int,
    output_tokens: int,
    cost_usd: Decimal | None,
    oracle: bool,
    provider_name: str | None,
    model_name: str | None,
) -> BaselineResult:
    passed = test_exit_code == 0
    changed_correct = set(patch_result.changed_paths).issubset(
        set(workspace.fixture.task.allowed_paths)
    )
    return BaselineResult(
        task_id=workspace.fixture.task.id,
        baseline=baseline,
        status=RunStatus.COMPLETED if passed and changed_correct else RunStatus.FAILED,
        test_passed=passed,
        patch_applied=True,
        changed_files_correct=changed_correct,
        failure_category=(
            None
            if passed and changed_correct
            else "TEST_UNDERSTANDING"
            if changed_correct
            else "PATCH_INVALID"
        ),
        patch_artifact_id=patch_result.artifact_id,
        model_calls=model_calls,
        tool_calls=2,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cost_usd=cost_usd,
        duration_ms=max(int((time.monotonic() - started) * 1_000), 0),
        oracle=oracle,
        provider_name=provider_name,
        model_name=model_name,
    )


def _provider_value(provider: ModelProvider, attribute: str, default: str) -> str:
    value = getattr(provider, attribute, default)
    return value if isinstance(value, str) else default


async def _validate_completion(
    run: AgentRun,
    observations: tuple[Observation, ...],
) -> CompletionValidation:
    _ = run
    for observation in reversed(observations):
        exit_code = observation.structured_data.get("exit_code")
        if isinstance(exit_code, int):
            passed = exit_code == 0
            return CompletionValidation(
                passed=passed,
                summary="tests passed" if passed else "tests failed",
                acceptance_kind=AcceptanceKind.TESTED,
                test_status=TestStatus.PASSED if passed else TestStatus.FAILED,
            )
    return CompletionValidation(
        passed=False,
        summary="no test evidence",
        acceptance_kind=AcceptanceKind.TESTED,
        test_status=TestStatus.UNKNOWN,
    )


def _failure_category(code: str | None) -> str:
    return {
        "MODEL_ERROR": "PROVIDER_ERROR",
        "ACTION_INVALID": "MODEL_PLANNING",
        "TOOL_ARGUMENT_INVALID": "TOOL_ARGUMENT",
        "TOOL_NOT_FOUND": "MODEL_PLANNING",
        "BUDGET_EXHAUSTED": "BUDGET_EXHAUSTED",
        "NO_PROGRESS": "NO_PROGRESS",
        "SANDBOX_UNAVAILABLE": "SANDBOX_ENVIRONMENT",
    }.get(code or "", "UNKNOWN")


def _event_trace(events: list[AgentEvent]) -> tuple[str, ...]:
    trace: list[str] = []
    for event in events:
        if isinstance(event, ActionParsedEvent):
            action = event.payload.action
            argument_keys = ",".join(sorted(getattr(action, "arguments", {}).keys()))
            trace.append(
                f"action:{action.type}:{getattr(action, 'tool_name', '-')}:keys={argument_keys}"
            )
            if isinstance(action, ToolCallAction) and action.tool_name == "run_tests":
                raw_targets = action.arguments.get("targets", [])
                if isinstance(raw_targets, list):
                    trace.append("test_targets:" + ",".join(str(item) for item in raw_targets))
        elif isinstance(event, PolicyDecidedEvent):
            trace.append(
                f"policy:{event.payload.decision.value}:"
                f"{event.payload.tool_name}:{event.payload.reason_code}"
            )
        elif isinstance(event, ToolFailedEvent):
            trace.append(f"tool_failed:{event.payload.tool_name}:{event.payload.error_code.value}")
    return tuple(trace)


class _MemoryEventStore:
    def __init__(self) -> None:
        self.events: list[AgentEvent] = []

    async def append(self, event: AgentEvent, *, expected_last_sequence: int) -> None:
        _ = expected_last_sequence
        self.events.append(event)

    async def list_events(
        self,
        run_id: UUID,
        *,
        after_sequence: int = 0,
        limit: int = 100,
    ) -> tuple[AgentEvent, ...]:
        return tuple(
            event
            for event in self.events
            if event.run_id == run_id and event.sequence > after_sequence
        )[:limit]

    async def latest_checkpoint(self, run_id: UUID) -> Checkpoint | None:
        _ = run_id
        return None

    async def save_checkpoint(self, checkpoint: Checkpoint) -> None:
        _ = checkpoint


def _failed(
    workspace: EvaluationWorkspace,
    baseline: Literal["b0", "b1"],
    started: float,
    failure_category: str,
    *,
    oracle: bool,
    model_calls: int = 0,
    tokens: tuple[int, int, Decimal | None] | None = None,
    model_name: str | None = None,
) -> BaselineResult:
    input_tokens, output_tokens, cost = tokens or (0, 0, None)
    return BaselineResult(
        task_id=workspace.fixture.task.id,
        baseline=baseline,
        status=RunStatus.FAILED,
        test_passed=False,
        patch_applied=False,
        changed_files_correct=False,
        failure_category=failure_category,
        patch_artifact_id=None,
        model_calls=model_calls,
        tool_calls=0,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cost_usd=cost,
        duration_ms=max(int((time.monotonic() - started) * 1_000), 0),
        oracle=oracle,
        model_name=model_name,
    )
