import asyncio
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import pytest

from repairpilot.adapters.workspace.handles import WorkspaceHandleStore
from repairpilot.adapters.workspace.local_workspace import LocalWorkspaceProvider
from repairpilot.domain.enums import WorkspaceKind, WorkspaceState
from repairpilot.domain.errors import WorkspaceUnavailable
from repairpilot.domain.workspace import WorkspaceSpec

NOW = datetime(2026, 11, 27, 12, tzinfo=UTC)
WORKSPACE_ID = UUID("00000000-0000-4000-8000-000000000201")


def git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ("git", "-C", str(repo), *args),
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return result.stdout.strip()


def make_source_repo(path: Path) -> tuple[Path, str, str]:
    path.mkdir()
    git(path, "init", "-b", "main")
    git(path, "config", "user.name", "RepairPilot Test")
    git(path, "config", "user.email", "repairpilot@example.invalid")
    (path / "value.py").write_text("VALUE = 1\n", encoding="utf-8")
    git(path, "add", "value.py")
    git(path, "commit", "-m", "initial")
    first = git(path, "rev-parse", "HEAD")
    (path / "value.py").write_text("VALUE = 2\n", encoding="utf-8")
    git(path, "add", "value.py")
    git(path, "commit", "-m", "second")
    second = git(path, "rev-parse", "HEAD")
    return path, first, second


def provider_for(
    tmp_path: Path,
    source: Path,
    *,
    repo_ref: str = "fixture",
) -> tuple[LocalWorkspaceProvider, WorkspaceHandleStore, Path]:
    workspace_root = tmp_path / "workspaces"
    handles = WorkspaceHandleStore()
    provider = LocalWorkspaceProvider(
        sources={repo_ref: source},
        workspace_root=workspace_root,
        handles=handles,
        clock=lambda: NOW,
        id_factory=lambda: WORKSPACE_ID,
    )
    return provider, handles, workspace_root


def test_create_copies_registered_source_without_changing_original(tmp_path: Path) -> None:
    source, first, _ = make_source_repo(tmp_path / "source")
    (source / "untracked.txt").write_text("host only\n", encoding="utf-8")
    provider, handles, _ = provider_for(tmp_path, source)

    workspace = asyncio.run(provider.create(WorkspaceSpec(repo_ref="fixture", base_commit=first)))

    handle = handles.get(workspace.workspace_id)
    assert workspace.kind is WorkspaceKind.DOCKER
    assert workspace.state is WorkspaceState.READY
    assert workspace.base_commit == first
    assert (handle.repo_root / "value.py").read_text(encoding="utf-8") == "VALUE = 1\n"
    assert not (handle.repo_root / "untracked.txt").exists()

    (handle.repo_root / "value.py").write_text("VALUE = 99\n", encoding="utf-8")
    assert (source / "value.py").read_text(encoding="utf-8") == "VALUE = 2\n"


def test_unknown_repo_ref_is_rejected_without_creating_directory(tmp_path: Path) -> None:
    source, _, _ = make_source_repo(tmp_path / "source")
    provider, handles, workspace_root = provider_for(tmp_path, source)

    with pytest.raises(WorkspaceUnavailable):
        asyncio.run(provider.create(WorkspaceSpec(repo_ref="unknown")))
    assert not (workspace_root / str(WORKSPACE_ID)).exists()
    with pytest.raises(WorkspaceUnavailable):
        handles.get(WORKSPACE_ID)


def test_base_commit_controls_snapshot_and_is_reported(tmp_path: Path) -> None:
    source, first, second = make_source_repo(tmp_path / "source")
    provider, handles, _ = provider_for(tmp_path, source)

    workspace = asyncio.run(provider.create(WorkspaceSpec(repo_ref="fixture", base_commit=first)))
    handle = handles.get(workspace.workspace_id)
    assert workspace.base_commit == first
    assert workspace.base_commit != second
    assert (handle.repo_root / "value.py").read_text(encoding="utf-8") == "VALUE = 1\n"


def test_snapshot_has_no_origin_or_host_git_config(tmp_path: Path) -> None:
    source, first, _ = make_source_repo(tmp_path / "source")
    provider, handles, _ = provider_for(tmp_path, source)

    workspace = asyncio.run(provider.create(WorkspaceSpec(repo_ref="fixture", base_commit=first)))
    repo = handles.get(workspace.workspace_id).repo_root
    remotes = git(repo, "remote")
    config = (repo / ".git" / "config").read_text(encoding="utf-8")
    assert remotes == ""
    assert str(source) not in config


def test_destroy_removes_repo_and_artifact_directories(tmp_path: Path) -> None:
    source, first, _ = make_source_repo(tmp_path / "source")
    provider, handles, _ = provider_for(tmp_path, source)

    workspace = asyncio.run(provider.create(WorkspaceSpec(repo_ref="fixture", base_commit=first)))
    handle = handles.get(workspace.workspace_id)
    (handle.artifacts_root / "output.txt").write_text("log\n", encoding="utf-8")
    asyncio.run(provider.destroy(workspace))

    assert not handle.repo_root.exists()
    assert not handle.artifacts_root.exists()
    with pytest.raises(WorkspaceUnavailable):
        handles.get(workspace.workspace_id)


def test_failed_create_removes_partial_workspace(tmp_path: Path) -> None:
    source, _, _ = make_source_repo(tmp_path / "source")
    provider, handles, workspace_root = provider_for(tmp_path, source)

    with pytest.raises(WorkspaceUnavailable):
        asyncio.run(
            provider.create(WorkspaceSpec(repo_ref="fixture", base_commit="not-a-real-commit"))
        )
    assert not (workspace_root / str(WORKSPACE_ID)).exists()
    with pytest.raises(WorkspaceUnavailable):
        handles.get(WORKSPACE_ID)


def test_workspace_attach_restores_read_and_patch_state(tmp_path: Path) -> None:
    source, first, _ = make_source_repo(tmp_path / "source")
    provider, original_handles, workspace_root = provider_for(tmp_path, source)
    workspace = asyncio.run(provider.create(WorkspaceSpec(repo_ref="fixture", base_commit=first)))
    original = original_handles.get(workspace.workspace_id)
    (original.repo_root / "value.py").write_text("VALUE = 42\n", encoding="utf-8")

    restored_handles = WorkspaceHandleStore()
    restored = LocalWorkspaceProvider(
        sources={"fixture": source},
        workspace_root=workspace_root,
        handles=restored_handles,
        clock=lambda: NOW,
        id_factory=lambda: WORKSPACE_ID,
    )
    attached = asyncio.run(restored.attach(workspace))

    assert attached == workspace
    assert (restored_handles.get(workspace.workspace_id).repo_root / "value.py").read_text(
        encoding="utf-8"
    ) == "VALUE = 42\n"


def test_workspace_attach_rejects_missing_or_wrong_commit(tmp_path: Path) -> None:
    source, first, _ = make_source_repo(tmp_path / "source")
    provider, _handles, workspace_root = provider_for(tmp_path, source)
    workspace = asyncio.run(provider.create(WorkspaceSpec(repo_ref="fixture", base_commit=first)))
    wrong = workspace.model_copy(update={"base_commit": "0" * 40})

    restored = LocalWorkspaceProvider(
        sources={"fixture": source},
        workspace_root=workspace_root,
        handles=WorkspaceHandleStore(),
        clock=lambda: NOW,
        id_factory=lambda: WORKSPACE_ID,
    )
    with pytest.raises(WorkspaceUnavailable):
        asyncio.run(restored.attach(wrong))

    asyncio.run(provider.destroy(workspace))
    with pytest.raises(WorkspaceUnavailable):
        asyncio.run(restored.attach(workspace))
