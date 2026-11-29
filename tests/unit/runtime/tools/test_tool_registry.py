import asyncio
from dataclasses import replace

import pytest
from pydantic import JsonValue

from repairpilot.domain.actions import ToolCallAction
from repairpilot.domain.base import DomainModel
from repairpilot.domain.enums import PolicyDecision, ToolPermissionMode
from repairpilot.domain.errors import ErrorCode, WorkspaceUnavailable
from repairpilot.domain.run import AgentRun
from repairpilot.runtime.tools.catalog import DEFAULT_TOOL_DEFINITIONS
from repairpilot.runtime.tools.registry import (
    ToolExecutionFailure,
    ToolHandler,
    ToolRegistry,
)
from repairpilot.runtime.tools.schemas import ReadFileResult
from tests.support.factories import make_run


def action(tool_name: str, arguments: dict[str, JsonValue]) -> ToolCallAction:
    return ToolCallAction(
        tool_name=tool_name,
        arguments=arguments,
        reason="test",
    )


def make_registry(
    handlers: dict[str, ToolHandler] | None = None,
    auto: frozenset[str] = frozenset(),
) -> ToolRegistry:
    return ToolRegistry(
        handlers=handlers or {},
        auto_enabled_tools=auto,
    )


def test_prepare_validates_without_calling_handler() -> None:
    called: list[DomainModel] = []

    async def handler(arguments: DomainModel, run: AgentRun) -> DomainModel:
        _ = run
        called.append(arguments)
        raise AssertionError("prepare must not execute")

    registry = make_registry({"read_file": handler})
    prepared = registry.prepare(
        action("read_file", {"path": "src/a.py", "end_line": 3}),
        make_run(),
    )
    assert prepared.decision is PolicyDecision.ALLOW
    assert prepared.arguments is not None
    assert called == []


def test_unknown_and_invalid_tools_are_denied_with_stable_codes() -> None:
    registry = make_registry()
    unknown = registry.prepare(action("shell", {}), make_run())
    invalid = registry.prepare(
        action("read_file", {"path": "src/a.py", "end_line": 0}),
        make_run(),
    )
    assert unknown.error_code is ErrorCode.TOOL_NOT_FOUND
    assert invalid.error_code is ErrorCode.TOOL_ARGUMENT_INVALID
    assert unknown.decision is PolicyDecision.DENY
    assert invalid.decision is PolicyDecision.DENY


def test_ask_and_trusted_auto_decisions() -> None:
    registry = make_registry(auto=frozenset({"run_tests"}))
    patch = registry.prepare(
        action("apply_patch", {"unified_diff": "--- a\n+++ b\n"}),
        make_run(),
    )
    tests = registry.prepare(action("run_tests", {}), make_run())
    assert patch.decision is PolicyDecision.ASK
    assert tests.decision is PolicyDecision.ALLOW


def test_apply_patch_preview_omits_patch_body_and_reports_paths() -> None:
    async def handler(arguments: DomainModel, run: AgentRun) -> DomainModel:
        _ = arguments, run
        raise AssertionError("preview must not execute")

    patch = (
        "diff --git a/src/value.py b/src/value.py\n"
        "--- a/src/value.py\n"
        "+++ b/src/value.py\n"
        "@@ -1 +1 @@\n"
        "-secret_before = 'do-not-expose'\n"
        "+secret_after = 'also-do-not-expose'\n"
    )
    registry = make_registry({"apply_patch": handler})

    prepared = registry.prepare(
        action("apply_patch", {"unified_diff": patch}),
        make_run(),
    )

    assert prepared.arguments_preview == {
        "changed_paths": ["src/value.py"],
        "patch_bytes": len(patch.encode("utf-8")),
        "paths_truncated": False,
    }
    assert "do-not-expose" not in str(prepared.arguments_preview)


def test_run_tests_preview_contains_only_targets_and_timeout() -> None:
    async def handler(arguments: DomainModel, run: AgentRun) -> DomainModel:
        _ = arguments, run
        raise AssertionError("preview must not execute")

    registry = make_registry({"run_tests": handler})

    prepared = registry.prepare(
        action(
            "run_tests",
            {"targets": ["tests/test_value.py::test_value"], "timeout_seconds": 120},
        ),
        make_run(),
    )

    assert prepared.arguments_preview == {
        "targets": ["tests/test_value.py::test_value"],
        "timeout_seconds": 120,
    }


def test_execute_requires_allow_and_valid_result() -> None:
    async def handler(arguments: DomainModel, run: AgentRun) -> DomainModel:
        _ = arguments, run
        return ReadFileResult(
            summary="read",
            path="src/a.py",
            start_line=1,
            end_line=2,
            content="ok",
            made_progress=True,
        )

    async def scenario() -> None:
        registry = make_registry({"read_file": handler})
        run = make_run()
        ask = registry.prepare(
            action("apply_patch", {"unified_diff": "--- a\n+++ b\n"}),
            run,
        )
        with pytest.raises(ToolExecutionFailure):
            await registry.execute(ask, run)

        allowed = registry.prepare(
            action("read_file", {"path": "src/a.py", "end_line": 2}),
            run,
        )
        result = await registry.execute(allowed, run)
        assert result.observation.status.value == "SUCCEEDED"
        assert result.made_progress is True

    asyncio.run(scenario())


def test_execute_approved_runs_ask_definition_exactly_through_handler() -> None:
    async def handler(arguments: DomainModel, run: AgentRun) -> DomainModel:
        _ = run
        assert arguments.model_dump() == {"path": "src/a.py", "start_line": 1, "end_line": 2}
        return ReadFileResult(
            summary="read",
            path="src/a.py",
            start_line=1,
            end_line=2,
            content="ok",
        )

    definition = replace(
        next(item for item in DEFAULT_TOOL_DEFINITIONS if item.name == "read_file"),
        permission_mode=ToolPermissionMode.ASK,
    )

    async def scenario() -> None:
        registry = ToolRegistry(
            handlers={"read_file": handler},
            definitions=(definition,),
        )
        run = make_run()
        prepared = registry.prepare(
            action("read_file", {"path": "src/a.py", "end_line": 2}),
            run,
        )
        with pytest.raises(ToolExecutionFailure):
            await registry.execute(prepared, run)

        result = await registry.execute_approved(prepared, run)

        assert result.observation.status.value == "SUCCEEDED"

    asyncio.run(scenario())


def test_registry_preserves_handler_domain_error_code() -> None:
    async def handler(arguments: DomainModel, run: AgentRun) -> DomainModel:
        _ = arguments, run
        raise WorkspaceUnavailable("workspace unavailable")

    async def scenario() -> None:
        registry = make_registry({"read_file": handler})
        run = make_run()
        prepared = registry.prepare(
            action("read_file", {"path": "src/a.py", "end_line": 2}),
            run,
        )
        with pytest.raises(ToolExecutionFailure) as failure:
            await registry.execute(prepared, run)
        assert failure.value.code is ErrorCode.WORKSPACE_UNAVAILABLE

    asyncio.run(scenario())


def test_registry_maps_handler_timeout_to_tool_timeout() -> None:
    async def slow_handler(arguments: DomainModel, run: AgentRun) -> DomainModel:
        _ = arguments, run
        await asyncio.sleep(1.1)
        return ReadFileResult(
            summary="too late",
            path="src/a.py",
            start_line=1,
            end_line=1,
            content="late",
        )

    definition = replace(
        next(item for item in DEFAULT_TOOL_DEFINITIONS if item.name == "read_file"),
        timeout_seconds=1,
    )

    async def scenario() -> None:
        registry = ToolRegistry(
            handlers={"read_file": slow_handler},
            definitions=(definition,),
        )
        run = make_run()
        prepared = registry.prepare(
            action("read_file", {"path": "src/a.py", "end_line": 1}),
            run,
        )
        with pytest.raises(ToolExecutionFailure) as failure:
            await registry.execute(prepared, run)
        assert failure.value.code is ErrorCode.TOOL_TIMEOUT

    asyncio.run(scenario())
