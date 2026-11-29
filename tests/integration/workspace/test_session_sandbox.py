import asyncio
import hashlib
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import pytest

from codeturn.adapters.sandbox.docker import DockerSandboxProvider, SandboxLimits
from codeturn.adapters.workspace.local_workspace import LocalWorkspaceRuntime
from codeturn.domain.artifacts import ArtifactRef
from codeturn.domain.workspace import WorkspaceSpec

pytestmark = pytest.mark.integration
NOW = datetime(2026, 11, 29, 12, tzinfo=UTC)


class MemoryArtifacts:
    def __init__(self) -> None:
        self.items: list[ArtifactRef] = []

    async def put(self, *, session_id, turn_id, kind, media_type, content):
        artifact_id = UUID(int=60_000 + len(self.items) + 1)
        artifact = ArtifactRef(
            artifact_id=artifact_id,
            session_id=session_id,
            turn_id=turn_id,
            kind=kind,
            media_type=media_type,
            size_bytes=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
            storage_ref=f"{artifact_id.hex}.bin",
            created_at=NOW,
        )
        self.items.append(artifact)
        return artifact

    async def get(self, artifact):
        _ = artifact
        return b""

    async def list(self, session_id):
        return tuple(item for item in self.items if item.session_id == session_id)


def make_repo(path: Path) -> None:
    path.mkdir()
    subprocess.run(("git", "-C", str(path), "init", "-b", "main"), check=True)
    subprocess.run(
        ("git", "-C", str(path), "config", "user.name", "CodeTurn Test"),
        check=True,
    )
    subprocess.run(
        ("git", "-C", str(path), "config", "user.email", "codeturn@example.invalid"),
        check=True,
    )
    (path / "test_ok.py").write_text(
        "def test_ok() -> None:\n    assert 2 + 2 == 4\n",
        encoding="utf-8",
    )
    subprocess.run(("git", "-C", str(path), "add", "test_ok.py"), check=True)
    subprocess.run(
        ("git", "-C", str(path), "commit", "-m", "initial"),
        check=True,
        capture_output=True,
    )


def test_docker_sandbox_runs_bound_workspace_tests(tmp_path: Path) -> None:
    async def scenario() -> None:
        sources = tmp_path / "sources"
        sources.mkdir()
        make_repo(sources / "demo")
        runtime = LocalWorkspaceRuntime(
            allowed_root=sources,
            workspace_root=tmp_path / "workspaces",
            clock=lambda: NOW,
            id_factory=lambda: UUID(int=61_000),
        )
        workspace = await runtime.create(WorkspaceSpec(repository_ref="local:demo"))
        artifacts = MemoryArtifacts()
        sandbox = DockerSandboxProvider(
            handles=runtime.handles,
            artifacts=artifacts,  # pyright: ignore[reportArgumentType]
            image="repairpilot-sandbox:py314-v1",
            limits=SandboxLimits(
                cpu=1.0,
                memory_bytes=512 * 1024 * 1024,
                pids=64,
                max_file_bytes=1_048_576,
                max_open_files=128,
            ),
        )
        result = await sandbox.execute(
            workspace,
            session_id=UUID(int=61_001),
            turn_id=UUID(int=61_002),
            tool_call_id=UUID(int=61_003),
            command=("python", "-m", "pytest", "-q"),
            timeout_seconds=60,
            max_output_bytes=262_144,
        )

        assert result.exit_code == 0
        assert "1 passed" in result.stdout_summary
        assert result.stdout_artifact_id is not None
        assert result.stderr_artifact_id is not None
        assert len(artifacts.items) == 2

    asyncio.run(scenario())
