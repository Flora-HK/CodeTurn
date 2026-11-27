import asyncio
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import pytest

from repairpilot.adapters.sandbox.policy import TestCommandPolicy
from repairpilot.adapters.tools.files import WorkspaceReadHandlers
from repairpilot.adapters.tools.git import WorkspaceGitHandlers
from repairpilot.adapters.tools.tests import WorkspaceTestHandlers
from repairpilot.adapters.tools.wiring import build_real_tool_handlers
from repairpilot.adapters.workspace.handles import WorkspaceHandle, WorkspaceHandleStore
from repairpilot.domain.actions import ToolCallAction
from repairpilot.domain.enums import PolicyDecision
from repairpilot.domain.run import AgentRun
from repairpilot.domain.tooling import CommandResult
from repairpilot.domain.workspace import WorkspaceRef
from repairpilot.runtime.tools.registry import (
    ToolExecutionFailure,
    ToolHandler,
    ToolRegistry,
)
from tests.support.factories import make_run

NOW = datetime(2026, 11, 27, 12, tzinfo=UTC)
WORKSPACE_ID = UUID("00000000-0000-4000-8000-000000000101")


class FakeSandbox:
    async def execute(
        self,
        workspace: WorkspaceRef,
        run_id: UUID,
        command: tuple[str, ...],
        *,
        timeout_seconds: int,
        max_output_bytes: int,
    ) -> CommandResult:
        _ = workspace, run_id, timeout_seconds, max_output_bytes
        return CommandResult(
            exit_code=0,
            timed_out=False,
            duration_ms=1,
            stdout_summary=f"{' '.join(command)} passed",
        )


def setup_tools(
    tmp_path: Path,
) -> tuple[dict[str, ToolHandler], ToolRegistry, AgentRun, Path]:
    repo = tmp_path / "repo"
    artifacts = tmp_path / "artifacts"
    repo.mkdir()
    artifacts.mkdir()
    subprocess.run(
        ("git", "-C", str(repo), "init", "-b", "main"),
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ("git", "-C", str(repo), "config", "user.name", "RepairPilot Test"),
        check=True,
    )
    subprocess.run(
        ("git", "-C", str(repo), "config", "user.email", "repairpilot@example.invalid"),
        check=True,
    )
    (repo / "value.py").write_text("value = 1\n", encoding="utf-8", newline="\n")
    subprocess.run(
        ("git", "-C", str(repo), "add", "value.py"),
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ("git", "-C", str(repo), "commit", "-m", "initial"),
        check=True,
        capture_output=True,
    )
    handles = WorkspaceHandleStore()
    handles.add(
        WorkspaceHandle(
            workspace_id=WORKSPACE_ID,
            repo_root=repo,
            artifacts_root=artifacts,
        )
    )
    read_tools = WorkspaceReadHandlers(handles)
    git_tools = WorkspaceGitHandlers(handles)
    test_tools = WorkspaceTestHandlers(
        sandbox=FakeSandbox(),
        policy=TestCommandPolicy(),
    )
    handlers = build_real_tool_handlers(
        read_tools=read_tools,
        git_tools=git_tools,
        test_tools=test_tools,
    )
    run = make_run()
    return handlers, ToolRegistry(handlers=handlers), run, repo


def test_handler_mapping_contains_exact_six_names(tmp_path: Path) -> None:
    handlers, _, _, _ = setup_tools(tmp_path)
    assert set(handlers) == {
        "list_files",
        "search_code",
        "read_file",
        "apply_patch",
        "run_tests",
        "git_diff",
    }


def test_real_read_handler_is_allowed_through_registry(tmp_path: Path) -> None:
    _, registry, run, _ = setup_tools(tmp_path)

    async def scenario() -> None:
        prepared = registry.prepare(
            ToolCallAction(
                tool_name="read_file",
                arguments={"path": "value.py", "end_line": 1},
                reason="inspect",
            ),
            run,
        )
        result = await registry.execute(prepared, run)
        assert result.observation.status.value == "SUCCEEDED"
        assert result.observation.structured_data["content"] == "value = 1\n"

    asyncio.run(scenario())


def test_real_patch_and_tests_remain_ask_by_default(tmp_path: Path) -> None:
    _, registry, run, repo = setup_tools(tmp_path)
    patch = (
        "diff --git a/value.py b/value.py\n"
        "--- a/value.py\n"
        "+++ b/value.py\n"
        "@@ -1 +1 @@\n"
        "-value = 1\n"
        "+value = 2\n"
    )

    async def scenario() -> None:
        patch_call = registry.prepare(
            ToolCallAction(
                tool_name="apply_patch",
                arguments={"unified_diff": patch},
                reason="fix",
            ),
            run,
        )
        tests_call = registry.prepare(
            ToolCallAction(
                tool_name="run_tests",
                arguments={},
                reason="test",
            ),
            run,
        )
        assert patch_call.decision is PolicyDecision.ASK
        assert tests_call.decision is PolicyDecision.ASK
        with pytest.raises(ToolExecutionFailure):
            await registry.execute(patch_call, run)
        with pytest.raises(ToolExecutionFailure):
            await registry.execute(tests_call, run)

    asyncio.run(scenario())
    assert repo.joinpath("value.py").read_text(encoding="utf-8") == "value = 1\n"


def test_trusted_auto_runs_patch_through_registry(tmp_path: Path) -> None:
    handlers, _, run, repo = setup_tools(tmp_path)
    registry = ToolRegistry(
        handlers=handlers,
        auto_enabled_tools=frozenset({"apply_patch"}),
    )
    patch = (
        "diff --git a/value.py b/value.py\n"
        "--- a/value.py\n"
        "+++ b/value.py\n"
        "@@ -1 +1 @@\n"
        "-value = 1\n"
        "+value = 2\n"
    )

    async def scenario() -> None:
        prepared = registry.prepare(
            ToolCallAction(
                tool_name="apply_patch",
                arguments={"unified_diff": patch},
                reason="fix",
            ),
            run,
        )
        assert prepared.decision is PolicyDecision.ALLOW
        result = await registry.execute(prepared, run)
        assert result.made_progress is True

    asyncio.run(scenario())
    assert repo.joinpath("value.py").read_text(encoding="utf-8") == "value = 2\n"
