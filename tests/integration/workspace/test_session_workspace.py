import asyncio
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import pytest

from codeturn.adapters.tools.git import WorkspaceGitHandlers
from codeturn.adapters.workspace.local_workspace import LocalWorkspaceRuntime
from codeturn.domain.artifacts import ArtifactRef
from codeturn.domain.enums import WorkspaceState
from codeturn.domain.errors import DomainError, ErrorCode, WorkspaceEscape
from codeturn.domain.tooling import ToolExecutionScope
from codeturn.domain.workspace import WorkspaceSpec
from codeturn.runtime.tools.schemas import ApplyPatchArguments

pytestmark = pytest.mark.integration
NOW = datetime(2026, 11, 29, 12, tzinfo=UTC)


def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ("git", "-C", str(repo), *args),
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    ).stdout.strip()


def make_repo(path: Path) -> str:
    path.mkdir()
    git(path, "init", "-b", "main")
    git(path, "config", "user.name", "CodeTurn Test")
    git(path, "config", "user.email", "codeturn@example.invalid")
    (path / "module.py").write_text("VALUE = 1\n", encoding="utf-8")
    git(path, "add", "module.py")
    git(path, "commit", "-m", "initial")
    return git(path, "rev-parse", "HEAD")


def ids():
    value = 0

    def next_id() -> UUID:
        nonlocal value
        value += 1
        return UUID(int=value)

    return next_id


def test_workspace_creates_snapshot_removes_origin_and_reuses_handle(
    tmp_path: Path,
) -> None:
    async def scenario() -> None:
        source_root = tmp_path / "sources"
        source = source_root / "demo"
        source_root.mkdir()
        commit = make_repo(source)
        clock_value = [NOW]

        def clock() -> datetime:
            clock_value[0] += timedelta(microseconds=1)
            return clock_value[0]

        runtime = LocalWorkspaceRuntime(
            allowed_root=source_root,
            workspace_root=tmp_path / "workspaces",
            clock=clock,
            id_factory=ids(),
        )
        workspace = await runtime.create(
            WorkspaceSpec(repository_ref="local:demo", base_commit=commit)
        )
        attached = await runtime.attach(workspace)

        assert workspace.state is WorkspaceState.READY
        assert attached.workspace_id == workspace.workspace_id
        assert attached.base_commit == commit
        handle = runtime.handle_for(workspace)
        assert handle.repo_root.is_dir()
        assert git(handle.repo_root, "remote") == ""
        assert (handle.repo_root / "module.py").read_text(encoding="utf-8") == "VALUE = 1\n"
        assert (source / "module.py").read_text(encoding="utf-8") == "VALUE = 1\n"
        assert git(source, "rev-parse", "HEAD") == commit

    asyncio.run(scenario())


def test_workspace_attach_uses_recorded_current_head(tmp_path: Path) -> None:
    async def scenario() -> None:
        source_root = tmp_path / "sources"
        source = source_root / "demo"
        source_root.mkdir()
        commit = make_repo(source)
        runtime = LocalWorkspaceRuntime(
            allowed_root=source_root,
            workspace_root=tmp_path / "workspaces",
            clock=lambda: NOW,
            id_factory=ids(),
        )
        workspace = await runtime.create(
            WorkspaceSpec(repository_ref="local:demo", base_commit=commit)
        )
        handle = runtime.handle_for(workspace)
        (handle.repo_root / "module.py").write_text(
            "VALUE = 2\n",
            encoding="utf-8",
        )
        result_commit = await runtime.commit(workspace)
        recorded = workspace.model_copy(
            update={"head_commit": result_commit, "generation": 1}
        )

        attached = await runtime.attach(recorded)

        assert attached.state is WorkspaceState.READY
        assert getattr(attached, "head_commit", None) == result_commit

    asyncio.run(scenario())


def test_workspace_attach_migrates_legacy_ref_after_commit(tmp_path: Path) -> None:
    async def scenario() -> None:
        source_root = tmp_path / "sources"
        source = source_root / "demo"
        source_root.mkdir()
        commit = make_repo(source)
        runtime = LocalWorkspaceRuntime(
            allowed_root=source_root,
            workspace_root=tmp_path / "workspaces",
            clock=lambda: NOW,
            id_factory=ids(),
        )
        workspace = await runtime.create(
            WorkspaceSpec(repository_ref="local:demo", base_commit=commit)
        )
        handle = runtime.handle_for(workspace)
        (handle.repo_root / "module.py").write_text(
            "VALUE = 2\n",
            encoding="utf-8",
        )
        result_commit = await runtime.commit(workspace)
        legacy = workspace.model_copy(update={"head_commit": None})

        attached = await runtime.attach(legacy)

        assert attached.state is WorkspaceState.READY
        assert getattr(attached, "head_commit", None) == result_commit

    asyncio.run(scenario())


def test_workspace_attach_rejects_recorded_head_drift(tmp_path: Path) -> None:
    async def scenario() -> None:
        source_root = tmp_path / "sources"
        source = source_root / "demo"
        source_root.mkdir()
        commit = make_repo(source)
        runtime = LocalWorkspaceRuntime(
            allowed_root=source_root,
            workspace_root=tmp_path / "workspaces",
            clock=lambda: NOW,
            id_factory=ids(),
        )
        workspace = await runtime.create(
            WorkspaceSpec(repository_ref="local:demo", base_commit=commit)
        )
        handle = runtime.handle_for(workspace)
        (handle.repo_root / "module.py").write_text(
            "VALUE = 2\n",
            encoding="utf-8",
        )
        result_commit = await runtime.commit(workspace)
        drifted = workspace.model_copy(
            update={"head_commit": "f" * 40, "generation": 1}
        )

        attached = await runtime.attach(drifted)

        assert result_commit != "f" * 40
        assert attached.state is WorkspaceState.UNAVAILABLE

    asyncio.run(scenario())


def test_workspace_creates_empty_git_snapshot(tmp_path: Path) -> None:
    async def scenario() -> None:
        source_root = tmp_path / "sources"
        source_root.mkdir()
        runtime = LocalWorkspaceRuntime(
            allowed_root=source_root,
            workspace_root=tmp_path / "workspaces",
            clock=lambda: NOW,
            id_factory=ids(),
        )

        workspace = await runtime.create(WorkspaceSpec(repository_ref=None))
        handle = runtime.handle_for(workspace)

        assert workspace.state is WorkspaceState.READY
        assert handle.repo_root.is_dir()
        assert (handle.repo_root.parent / "tmp").is_dir()
        assert git(handle.repo_root, "rev-parse", "--verify", "HEAD")
        assert git(handle.repo_root, "status", "--porcelain") == ""

    asyncio.run(scenario())


class ArtifactStub:
    async def put(self, **values):
        content = values["content"]
        return ArtifactRef(
            artifact_id=UUID(int=88_001),
            session_id=values["session_id"],
            turn_id=values["turn_id"],
            kind=values["kind"],
            media_type=values["media_type"],
            size_bytes=len(content),
            sha256="0" * 64,
            storage_ref="stub.bin",
            created_at=NOW,
        )

    async def get(self, artifact):
        _ = artifact
        return b""

    async def list(self, session_id):
        _ = session_id
        return ()


def test_apply_patch_rejects_path_escape(tmp_path: Path) -> None:
    async def scenario() -> None:
        sources = tmp_path / "sources"
        sources.mkdir()
        source = sources / "demo"
        commit = make_repo(source)
        runtime = LocalWorkspaceRuntime(
            allowed_root=sources,
            workspace_root=tmp_path / "workspaces",
            clock=lambda: NOW,
            id_factory=ids(),
        )
        workspace = await runtime.create(
            WorkspaceSpec(repository_ref="local:demo", base_commit=commit)
        )
        handler = WorkspaceGitHandlers(
            handles=runtime.handles,
            artifacts=ArtifactStub(),  # pyright: ignore[reportArgumentType]
        )
        scope = ToolExecutionScope(
            session_id=UUID(int=88_002),
            turn_id=UUID(int=88_003),
            tool_call_id=UUID(int=88_004),
            workspace_ref=workspace,
        )
        patch = (
            "diff --git a/../outside.py b/../outside.py\n"
            "--- a/../outside.py\n"
            "+++ b/../outside.py\n"
            "@@ -0,0 +1 @@\n"
            "+escaped\n"
        )
        with pytest.raises(WorkspaceEscape):
            await handler.apply_patch(
                ApplyPatchArguments(unified_diff=patch),
                scope,
            )

    asyncio.run(scenario())


def test_apply_patch_classifies_corrupt_diff_as_argument_invalid(
    tmp_path: Path,
) -> None:
    async def scenario() -> None:
        sources = tmp_path / "sources"
        sources.mkdir()
        source = sources / "demo"
        commit = make_repo(source)
        runtime = LocalWorkspaceRuntime(
            allowed_root=sources,
            workspace_root=tmp_path / "workspaces",
            clock=lambda: NOW,
            id_factory=ids(),
        )
        workspace = await runtime.create(
            WorkspaceSpec(repository_ref="local:demo", base_commit=commit)
        )
        handler = WorkspaceGitHandlers(
            handles=runtime.handles,
            artifacts=ArtifactStub(),  # pyright: ignore[reportArgumentType]
        )
        scope = ToolExecutionScope(
            session_id=UUID(int=88_002),
            turn_id=UUID(int=88_003),
            tool_call_id=UUID(int=88_004),
            workspace_ref=workspace,
        )
        patch = (
            "--- /dev/null\n"
            "+++ b/explanation.py\n"
            "@@ -0,0 +1,3 @@\n"
            "+def explain() -> str:\n"
            "+    return \"ok\"\n"
        )

        with pytest.raises(DomainError) as raised:
            await handler.apply_patch(
                ApplyPatchArguments(unified_diff=patch),
                scope,
            )

        assert raised.value.code is ErrorCode.TOOL_ARGUMENT_INVALID

    asyncio.run(scenario())
