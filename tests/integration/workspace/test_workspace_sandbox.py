import asyncio
import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import pytest
from pydantic import JsonValue

from repairpilot.adapters.artifacts.local import LocalArtifactStore, LocalArtifactWriter
from repairpilot.adapters.sandbox.docker import DockerSandboxProvider, SandboxLimits
from repairpilot.adapters.sandbox.policy import TestCommandPolicy
from repairpilot.adapters.tools.files import WorkspaceReadHandlers
from repairpilot.adapters.tools.git import WorkspaceGitHandlers
from repairpilot.adapters.tools.tests import WorkspaceTestHandlers
from repairpilot.adapters.tools.wiring import build_real_tool_handlers
from repairpilot.adapters.workspace.handles import WorkspaceHandleStore
from repairpilot.adapters.workspace.local_workspace import LocalWorkspaceProvider
from repairpilot.domain.actions import ToolCallAction
from repairpilot.domain.enums import RunStatus
from repairpilot.domain.run import AgentRun
from repairpilot.domain.tooling import Observation
from repairpilot.domain.workspace import WorkspaceSpec
from repairpilot.runtime.tools.registry import ToolRegistry
from tests.support.factories import make_run

pytestmark = pytest.mark.integration

NOW = datetime(2026, 11, 27, 12, tzinfo=UTC)
WORKSPACE_ID = UUID("00000000-0000-4000-8000-000000000601")


def git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ("git", "-C", str(repo), *args),
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return result.stdout.strip()


def make_failing_repository(path: Path) -> str:
    path.mkdir()
    git(path, "init", "-b", "main")
    git(path, "config", "user.name", "RepairPilot Test")
    git(path, "config", "user.email", "repairpilot@example.invalid")
    (path / "calc.py").write_text(
        "def add(left: int, right: int) -> int:\n    return 4\n",
        encoding="utf-8",
        newline="\n",
    )
    (path / "test_calc.py").write_text(
        "from calc import add\n\ndef test_add() -> None:\n    assert add(1, 2) == 3\n",
        encoding="utf-8",
        newline="\n",
    )
    git(path, "add", "calc.py", "test_calc.py")
    git(path, "commit", "-m", "failing baseline")
    return git(path, "rev-parse", "HEAD")


def tool_action(tool_name: str, arguments: dict[str, JsonValue]) -> ToolCallAction:
    return ToolCallAction(
        tool_name=tool_name,
        arguments=arguments,
        reason="integration",
    )


def execute(
    registry: ToolRegistry,
    run: AgentRun,
    tool_name: str,
    arguments: dict[str, JsonValue],
) -> Observation:
    async def scenario() -> Observation:
        prepared = registry.prepare(tool_action(tool_name, arguments), run)
        result = await registry.execute(prepared, run)
        return result.observation

    return asyncio.run(scenario())


def test_workspace_sandbox_repair_loop_and_cleanup(tmp_path: Path) -> None:
    source = tmp_path / "source"
    commit = make_failing_repository(source)
    workspace_root = tmp_path / "workspaces"
    handles = WorkspaceHandleStore()
    workspaces = LocalWorkspaceProvider(
        sources={"fixture": source},
        workspace_root=workspace_root,
        handles=handles,
        clock=lambda: NOW,
        id_factory=lambda: WORKSPACE_ID,
    )
    workspace = asyncio.run(
        workspaces.create(WorkspaceSpec(repo_ref="fixture", base_commit=commit))
    )
    handle = handles.get(workspace.workspace_id)
    artifact_ids = iter(UUID(f"00000000-0000-4000-8000-{index:012d}") for index in range(700, 720))
    artifacts = LocalArtifactStore(
        LocalArtifactWriter(
            artifact_root=tmp_path / "artifact-storage",
            id_factory=lambda: next(artifact_ids),
            clock=lambda: NOW,
        )
    )
    sandbox = DockerSandboxProvider(
        handles=handles,
        artifacts=artifacts,
        image=os.environ.get(
            "REPAIRPILOT_SANDBOX_IMAGE",
            "repairpilot-sandbox:py314-v1",
        ),
        limits=SandboxLimits(
            cpu=1.0,
            memory_bytes=512 * 1024 * 1024,
            pids=64,
            max_file_bytes=1_048_576,
            max_open_files=128,
        ),
    )
    read_tools = WorkspaceReadHandlers(handles)
    git_tools = WorkspaceGitHandlers(handles)
    test_tools = WorkspaceTestHandlers(
        sandbox=sandbox,
        policy=TestCommandPolicy(),
    )
    registry = ToolRegistry(
        handlers=build_real_tool_handlers(
            read_tools=read_tools,
            git_tools=git_tools,
            test_tools=test_tools,
        ),
        auto_enabled_tools=frozenset({"apply_patch", "run_tests"}),
    )
    run = make_run().model_copy(
        update={
            "spec": make_run().spec.model_copy(
                update={
                    "repo_ref": "fixture",
                    "base_commit": commit,
                    "test_command": ("python", "-m", "pytest", "-q"),
                }
            ),
            "workspace_ref": workspace,
        }
    )

    failed = execute(registry, run, "run_tests", {})
    assert failed.structured_data["exit_code"] == 1
    assert failed.structured_data["tests_failed"] == 1
    assert failed.structured_data["stdout_artifact_id"] is not None
    assert run.status is RunStatus.CREATED

    patch = (
        "diff --git a/calc.py b/calc.py\n"
        "--- a/calc.py\n"
        "+++ b/calc.py\n"
        "@@ -1,2 +1,2 @@\n"
        " def add(left: int, right: int) -> int:\n"
        "-    return 4\n"
        "+    return left + right\n"
    )
    applied = execute(registry, run, "apply_patch", {"unified_diff": patch})
    assert applied.structured_data["changed_paths"] == ["calc.py"]

    passed = execute(registry, run, "run_tests", {})
    assert passed.structured_data["exit_code"] == 0
    assert passed.structured_data["tests_passed"] == 1
    assert passed.structured_data["tests_failed"] == 0

    diff = execute(registry, run, "git_diff", {})
    assert "+    return left + right" in str(diff.structured_data["diff"])
    assert (source / "calc.py").read_text(encoding="utf-8") == (
        "def add(left: int, right: int) -> int:\n    return 4\n"
    )

    asyncio.run(workspaces.destroy(workspace))
    assert not handle.repo_root.exists()
    assert not handle.temp_root.exists()
