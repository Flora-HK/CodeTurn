import asyncio
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import pytest

from repairpilot.adapters.artifacts.local import LocalArtifactStore, LocalArtifactWriter
from repairpilot.adapters.tools.git import WorkspaceGitHandlers
from repairpilot.adapters.workspace.handles import WorkspaceHandle, WorkspaceHandleStore
from repairpilot.domain.enums import ArtifactKind
from repairpilot.domain.errors import WorkspaceEscape
from repairpilot.domain.run import AgentRun
from repairpilot.ports.artifact_store import ArtifactStore
from repairpilot.runtime.tools.schemas import (
    ApplyPatchArguments,
    ApplyPatchResult,
    GitDiffArguments,
    GitDiffResult,
)
from tests.support.factories import make_run

WORKSPACE_ID = UUID("00000000-0000-4000-8000-000000000101")


def git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ("git", "-C", str(repo), *args),
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return result.stdout.strip()


def handlers_for(
    tmp_path: Path,
    *,
    artifacts: ArtifactStore | None = None,
) -> tuple[WorkspaceGitHandlers, AgentRun, Path]:
    repo = tmp_path / "repo"
    temp = tmp_path / "tmp"
    repo.mkdir()
    temp.mkdir()
    git(repo, "init", "-b", "main")
    git(repo, "config", "user.name", "RepairPilot Test")
    git(repo, "config", "user.email", "repairpilot@example.invalid")
    (repo / "value.py").write_text("value = 1\n", encoding="utf-8")
    (repo / "other.py").write_text("other = 1\n", encoding="utf-8")
    git(repo, "add", "value.py", "other.py")
    git(repo, "commit", "-m", "initial")
    handles = WorkspaceHandleStore()
    handles.add(
        WorkspaceHandle(
            workspace_id=WORKSPACE_ID,
            repo_root=repo,
            temp_root=temp,
        )
    )
    return WorkspaceGitHandlers(handles, artifacts), make_run(), repo


def replacement_patch(path: str = "value.py") -> str:
    return (
        f"diff --git a/{path} b/{path}\n"
        f"--- a/{path}\n"
        f"+++ b/{path}\n"
        "@@ -1 +1 @@\n"
        "-value = 1\n"
        "+value = 2\n"
    )


def test_patch_headers_reject_escape_before_git_apply(tmp_path: Path) -> None:
    handlers, run, repo = handlers_for(tmp_path)
    outside = tmp_path / "outside.py"
    outside.write_text("outside = 1\n", encoding="utf-8")
    patch = replacement_patch("../outside.py")

    with pytest.raises(WorkspaceEscape):
        asyncio.run(handlers.apply_patch(ApplyPatchArguments(unified_diff=patch), run))

    assert outside.read_text(encoding="utf-8") == "outside = 1\n"
    assert (repo / "value.py").read_text(encoding="utf-8") == "value = 1\n"


def test_failed_patch_check_does_not_modify_workspace(tmp_path: Path) -> None:
    handlers, run, repo = handlers_for(tmp_path)
    patch = replacement_patch().replace("-value = 1", "-value = 999")

    with pytest.raises(ValueError):
        asyncio.run(handlers.apply_patch(ApplyPatchArguments(unified_diff=patch), run))

    assert (repo / "value.py").read_text(encoding="utf-8") == "value = 1\n"


def test_apply_patch_changes_file_inside_workspace(tmp_path: Path) -> None:
    handlers, run, repo = handlers_for(tmp_path)
    patch = replacement_patch()

    result = asyncio.run(handlers.apply_patch(ApplyPatchArguments(unified_diff=patch), run))

    assert isinstance(result, ApplyPatchResult)
    assert (repo / "value.py").read_text(encoding="utf-8") == "value = 2\n"
    assert result.changed_paths == ("value.py",)
    assert result.bytes_applied == len(patch.encode("utf-8"))
    assert len(result.patch_sha256) == 64
    assert result.made_progress is True


def test_apply_patch_persists_the_exact_patch_artifact(tmp_path: Path) -> None:
    artifact_id = UUID("00000000-0000-4000-8000-000000009901")
    store = LocalArtifactStore(
        LocalArtifactWriter(
            artifact_root=tmp_path / "artifacts",
            id_factory=lambda: artifact_id,
            clock=lambda: datetime(2026, 11, 28, tzinfo=UTC),
        )
    )
    handlers, run, _ = handlers_for(tmp_path, artifacts=store)
    patch = replacement_patch()

    result = asyncio.run(handlers.apply_patch(ApplyPatchArguments(unified_diff=patch), run))

    assert result.artifact_id == artifact_id
    references = asyncio.run(store.list(run.id))
    assert len(references) == 1
    assert references[0].kind is ArtifactKind.PATCH
    assert asyncio.run(store.get(references[0])) == patch.encode("utf-8")


def test_git_diff_returns_only_selected_workspace_paths(tmp_path: Path) -> None:
    handlers, run, repo = handlers_for(tmp_path)
    (repo / "value.py").write_text("value = 2\n", encoding="utf-8")
    (repo / "other.py").write_text("other = 2\n", encoding="utf-8")

    result = asyncio.run(
        handlers.git_diff(
            GitDiffArguments(paths=("value.py",), context_lines=1),
            run,
        )
    )

    assert isinstance(result, GitDiffResult)
    assert "value = 2" in result.diff
    assert "other = 2" not in result.diff
    assert result.changed_files == 1
    assert result.truncated is False
    assert result.made_progress is True


def test_git_diff_includes_bounded_untracked_file(tmp_path: Path) -> None:
    handlers, run, repo = handlers_for(tmp_path)
    (repo / "new.py").write_text("new = 1\n", encoding="utf-8")

    result = asyncio.run(
        handlers.git_diff(
            GitDiffArguments(paths=("new.py",), include_untracked=True),
            run,
        )
    )

    assert "+++ b/new.py" in result.diff
    assert "+new = 1" in result.diff
    assert result.changed_files == 1


def test_git_tools_disable_external_diff_commands(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    handlers, run, repo = handlers_for(tmp_path)
    marker = tmp_path / "external-diff-ran"
    config = tmp_path / "host-gitconfig"
    config.write_text(
        f"[diff]\n\texternal = powershell -Command New-Item '{marker}'\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    (repo / "value.py").write_text("value = 2\n", encoding="utf-8")

    result = asyncio.run(handlers.git_diff(GitDiffArguments(), run))

    assert "value = 2" in result.diff
    assert not marker.exists()
