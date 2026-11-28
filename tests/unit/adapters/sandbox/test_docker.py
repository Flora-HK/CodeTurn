import asyncio
import os
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import pytest

from repairpilot.adapters.artifacts.local import LocalArtifactStore, LocalArtifactWriter
from repairpilot.adapters.sandbox.docker import (
    DockerSandboxProvider,
    ProcessResult,
    ProcessRunner,
    SandboxLimits,
    container_user,
)
from repairpilot.adapters.workspace.handles import WorkspaceHandle, WorkspaceHandleStore
from repairpilot.domain.enums import WorkspaceKind, WorkspaceState
from repairpilot.domain.errors import SandboxUnavailable, ToolTimeout
from repairpilot.domain.workspace import WorkspaceRef
from tests.support.factories import make_run

NOW = datetime(2026, 11, 27, 12, tzinfo=UTC)
WORKSPACE_ID = UUID("00000000-0000-4000-8000-000000000401")


def provider_for(
    tmp_path: Path,
    runner: ProcessRunner,
) -> tuple[DockerSandboxProvider, WorkspaceRef, Path]:
    repo = tmp_path / "repo"
    temp = tmp_path / "tmp"
    artifact_root = tmp_path / "artifacts"
    repo.mkdir()
    temp.mkdir()
    handles = WorkspaceHandleStore()
    handles.add(
        WorkspaceHandle(
            workspace_id=WORKSPACE_ID,
            repo_root=repo,
            temp_root=temp,
        )
    )
    artifact_ids = iter(
        (
            UUID("00000000-0000-4000-8000-000000000402"),
            UUID("00000000-0000-4000-8000-000000000403"),
        )
    )
    artifacts_writer = LocalArtifactStore(
        LocalArtifactWriter(
            artifact_root=artifact_root,
            id_factory=lambda: next(artifact_ids),
            clock=lambda: NOW,
            max_bytes=1_024,
        )
    )
    provider = DockerSandboxProvider(
        handles=handles,
        artifacts=artifacts_writer,
        image="repairpilot-sandbox:py314-v1",
        limits=SandboxLimits(
            cpu=1.0,
            memory_bytes=512 * 1024 * 1024,
            pids=64,
            max_file_bytes=1_048_576,
            max_open_files=128,
        ),
        process_runner=runner,
    )
    workspace = make_run().workspace_ref.model_copy(
        update={
            "workspace_id": WORKSPACE_ID,
            "kind": WorkspaceKind.DOCKER,
            "state": WorkspaceState.READY,
            "created_at": NOW,
        }
    )
    return provider, workspace, repo


def test_docker_arguments_disable_network_and_harden_container(
    tmp_path: Path,
) -> None:
    calls: list[tuple[tuple[str, ...], float, int]] = []

    async def runner(
        command: tuple[str, ...],
        timeout_seconds: float,
        max_output_bytes: int,
    ) -> ProcessResult:
        calls.append((command, timeout_seconds, max_output_bytes))
        return ProcessResult(
            return_code=0,
            stdout=b"1 passed in 0.01s\n",
            stderr=b"",
            truncated=False,
            timed_out=False,
        )

    provider, workspace, repo = provider_for(tmp_path, runner)
    result = asyncio.run(
        provider.execute(
            workspace,
            make_run().id,
            ("pytest", "-q"),
            timeout_seconds=30,
            max_output_bytes=1_024,
        )
    )

    command = calls[0][0]
    assert result.exit_code == 0
    assert command[:2] == ("docker", "run")
    assert ("--network", "none") == command[
        command.index("--network") : command.index("--network") + 2
    ]
    assert "--read-only" in command
    user = command[command.index("--user") + 1]
    expected_user = "10001:10001" if os.name == "nt" else f"{os.getuid()}:{os.getgid()}"
    assert user == expected_user
    assert not user.startswith("0:")
    assert ("--cap-drop", "ALL") == command[
        command.index("--cap-drop") : command.index("--cap-drop") + 2
    ]
    assert ("--security-opt", "no-new-privileges") == command[
        command.index("--security-opt") : command.index("--security-opt") + 2
    ]
    assert ("--pids-limit", "64") == command[
        command.index("--pids-limit") : command.index("--pids-limit") + 2
    ]
    mount = command[command.index("--mount") + 1]
    assert f"source={repo.resolve()}" in mount
    assert "target=/workspace" in mount
    assert "docker.sock" not in " ".join(command)


def test_container_user_preserves_non_root_host_identity() -> None:
    assert container_user(1001, 1002) == "1001:1002"
    assert container_user(0, 0) == "10001:10001"
    assert container_user(None, None) == "10001:10001"


def test_timeout_maps_to_tool_timeout_and_removes_container(
    tmp_path: Path,
) -> None:
    calls: list[tuple[str, ...]] = []

    async def runner(
        command: tuple[str, ...],
        timeout_seconds: float,
        max_output_bytes: int,
    ) -> ProcessResult:
        _ = timeout_seconds, max_output_bytes
        calls.append(command)
        if command[1] == "run":
            return ProcessResult(
                return_code=-1,
                stdout=b"partial",
                stderr=b"",
                truncated=False,
                timed_out=True,
            )
        return ProcessResult(
            return_code=0,
            stdout=b"",
            stderr=b"",
            truncated=False,
            timed_out=False,
        )

    provider, workspace, _ = provider_for(tmp_path, runner)
    with pytest.raises(ToolTimeout):
        asyncio.run(
            provider.execute(
                workspace,
                make_run().id,
                ("pytest", "-q"),
                timeout_seconds=1,
                max_output_bytes=1_024,
            )
        )

    assert calls[-1][:3] == ("docker", "rm", "-f")


def test_missing_docker_maps_to_sandbox_unavailable(tmp_path: Path) -> None:
    async def runner(
        command: tuple[str, ...],
        timeout_seconds: float,
        max_output_bytes: int,
    ) -> ProcessResult:
        _ = command, timeout_seconds, max_output_bytes
        raise OSError("docker missing")

    provider, workspace, _ = provider_for(tmp_path, runner)
    with pytest.raises(SandboxUnavailable):
        asyncio.run(
            provider.execute(
                workspace,
                make_run().id,
                ("pytest", "-q"),
                timeout_seconds=1,
                max_output_bytes=1_024,
            )
        )
