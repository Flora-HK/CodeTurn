import asyncio
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from codeturn.adapters.tools.files import WorkspaceFileHandlers
from codeturn.adapters.workspace.local_workspace import LocalWorkspaceRuntime
from codeturn.adapters.workspace.snapshot import commit_workspace, initialize_empty_snapshot
from codeturn.domain.tooling import ToolExecutionScope
from codeturn.domain.workspace import WorkspaceSpec
from codeturn.runtime.tools.schemas import (
    GlobArguments,
    ListFilesArguments,
    RepositoryOverviewArguments,
)

NOW = datetime(2026, 12, 9, 10, tzinfo=UTC)


def test_list_files_defaults_to_top_level_and_requires_explicit_depth(
    tmp_path: Path,
) -> None:
    async def scenario() -> None:
        runtime, scope = await _workspace(tmp_path)
        (scope_root(tmp_path) / "src" / "nested").mkdir(parents=True)
        (scope_root(tmp_path) / "README.md").write_text("# Demo", encoding="utf-8")
        (scope_root(tmp_path) / "src" / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
        (scope_root(tmp_path) / "src" / "nested" / "deep.py").write_text(
            "DEEP = 2\n",
            encoding="utf-8",
        )

        handler = WorkspaceFileHandlers(runtime.handles)
        top_level = await handler.list_files(ListFilesArguments(), scope)
        depth_two = await handler.list_files(ListFilesArguments(depth=2), scope)
        recursive = await handler.list_files(
            ListFilesArguments(recursive=True),
            scope,
        )

        assert [entry.path for entry in top_level.entries] == ["README.md"]
        assert [entry.path for entry in depth_two.entries] == [
            "README.md",
            "src/app.py",
        ]
        assert [entry.path for entry in recursive.entries] == [
            "README.md",
            "src/app.py",
            "src/nested/deep.py",
        ]

    asyncio.run(scenario())


def test_glob_and_repository_overview_return_bounded_structure(
    tmp_path: Path,
) -> None:
    async def scenario() -> None:
        runtime, scope = await _workspace(tmp_path)
        root = scope_root(tmp_path)
        (root / "src").mkdir()
        (root / "README.md").write_text("# Demo", encoding="utf-8")
        (root / "pyproject.toml").write_text("[project]\nname='demo'\n", encoding="utf-8")
        (root / "src" / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
        (root / "src" / "util.py").write_text("HELPER = 2\n", encoding="utf-8")

        handler = WorkspaceFileHandlers(runtime.handles)
        matches = await handler.glob(
            GlobArguments(pattern="src/**/*.py"),
            scope,
        )
        overview = await handler.repository_overview(
            RepositoryOverviewArguments(),
            scope,
        )

        assert matches.paths == ("src/app.py", "src/util.py")
        assert overview.top_level == ("README.md", "pyproject.toml", "src")
        assert overview.entry_files == ("README.md", "pyproject.toml")
        assert "Python" in overview.file_types

    asyncio.run(scenario())


async def _workspace(tmp_path: Path) -> tuple[LocalWorkspaceRuntime, ToolExecutionScope]:
    source = tmp_path / "source"
    source.mkdir()
    await asyncio.to_thread(initialize_empty_snapshot, source)
    await asyncio.to_thread(commit_workspace, source)
    runtime = LocalWorkspaceRuntime(
        allowed_root=tmp_path,
        workspace_root=tmp_path / "workspaces",
        clock=lambda: NOW,
        id_factory=lambda: UUID(int=7101),
    )
    reference = await runtime.create(
        WorkspaceSpec(repository_ref="local:source")
    )
    scope = ToolExecutionScope(
        session_id=UUID(int=7102),
        turn_id=UUID(int=7103),
        tool_call_id=UUID(int=7104),
        workspace_ref=reference,
    )
    return runtime, scope


def scope_root(tmp_path: Path) -> Path:
    return tmp_path / "workspaces" / str(UUID(int=7101)) / "repo"
