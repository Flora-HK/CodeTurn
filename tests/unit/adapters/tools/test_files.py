import asyncio
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import pytest

from repairpilot.adapters.tools.files import WorkspaceReadHandlers
from repairpilot.adapters.workspace.handles import WorkspaceHandle, WorkspaceHandleStore
from repairpilot.domain.errors import WorkspaceEscape
from repairpilot.domain.run import AgentRun
from repairpilot.runtime.tools.schemas import (
    ListFilesArguments,
    ListFilesResult,
    ReadFileArguments,
    ReadFileResult,
    SearchCodeArguments,
    SearchCodeResult,
)
from tests.support.factories import make_run

NOW = datetime(2026, 11, 27, 12, tzinfo=UTC)
WORKSPACE_ID = UUID("00000000-0000-4000-8000-000000000101")


def handlers_for(tmp_path: Path) -> tuple[WorkspaceReadHandlers, AgentRun, Path]:
    repo = tmp_path / "repo"
    temp = tmp_path / "tmp"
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
    run = make_run()
    return WorkspaceReadHandlers(handles), run, repo


def test_list_files_is_sorted_and_respects_entry_limit(tmp_path: Path) -> None:
    handlers, run, repo = handlers_for(tmp_path)
    (repo / "z.py").write_text("z\n", encoding="utf-8")
    (repo / "a.py").write_text("a\n", encoding="utf-8")
    (repo / "folder").mkdir()
    (repo / "folder" / "b.py").write_text("b\n", encoding="utf-8")

    result = asyncio.run(
        handlers.list_files(
            ListFilesArguments(path=".", recursive=True, max_entries=2),
            run,
        )
    )

    assert isinstance(result, ListFilesResult)
    assert [entry.path for entry in result.entries] == ["a.py", "folder"]
    assert result.truncated is True
    assert result.made_progress is True


def test_list_files_root_only_returns_allowed_subtree(tmp_path: Path) -> None:
    handlers, _, repo = handlers_for(tmp_path)
    (repo / "src").mkdir()
    (repo / "src" / "allowed.py").write_text("allowed\n", encoding="utf-8")
    (repo / "outside.py").write_text("outside\n", encoding="utf-8")
    run = make_run().model_copy(
        update={"spec": make_run().spec.model_copy(update={"allowed_paths": ("src/",)})}
    )

    result = asyncio.run(handlers.list_files(ListFilesArguments(path=".", recursive=True), run))

    assert {entry.path for entry in result.entries} == {"src", "src/allowed.py"}


def test_list_files_hides_dot_entries_and_git_by_default(tmp_path: Path) -> None:
    handlers, run, repo = handlers_for(tmp_path)
    (repo / "visible.py").write_text("visible\n", encoding="utf-8")
    (repo / ".env").write_text("TOKEN=hidden\n", encoding="utf-8")
    (repo / ".git").mkdir()
    (repo / ".git" / "config").write_text("[core]\n", encoding="utf-8")

    default = asyncio.run(handlers.list_files(ListFilesArguments(), run))
    hidden = asyncio.run(handlers.list_files(ListFilesArguments(include_hidden=True), run))

    assert [entry.path for entry in default.entries] == ["visible.py"]
    assert {entry.path for entry in hidden.entries} == {
        ".env",
        "visible.py",
    }


def test_search_code_returns_relative_paths_and_line_numbers(tmp_path: Path) -> None:
    handlers, run, repo = handlers_for(tmp_path)
    (repo / "src").mkdir()
    (repo / "src" / "one.py").write_text(
        "first = 1\nneedle = 'x'\nlast = 2\n",
        encoding="utf-8",
    )

    result = asyncio.run(
        handlers.search_code(
            SearchCodeArguments(query="NEEDLE", path="src", glob="**/*.py"),
            run,
        )
    )

    assert isinstance(result, SearchCodeResult)
    assert [(match.path, match.line) for match in result.matches] == [("src/one.py", 2)]
    assert "needle" in result.matches[0].preview
    assert result.made_progress is True


def test_search_code_skips_binary_hidden_and_oversized_files(tmp_path: Path) -> None:
    handlers, run, repo = handlers_for(tmp_path)
    (repo / "binary.py").write_bytes(b"needle\x00binary")
    (repo / ".hidden.py").write_text("needle\n", encoding="utf-8")
    (repo / "large.py").write_text("needle\n" + ("x" * 1_000_001), encoding="utf-8")
    (repo / "wanted.py").write_text("needle\n", encoding="utf-8")

    result = asyncio.run(
        handlers.search_code(
            SearchCodeArguments(query="needle", path=".", glob="**/*.py"),
            run,
        )
    )

    assert [match.path for match in result.matches] == ["wanted.py"]


def test_read_file_returns_requested_lines_and_truncation_flag(tmp_path: Path) -> None:
    handlers, run, repo = handlers_for(tmp_path)
    (repo / "value.py").write_text("one\ntwo\nthree\nfour\n", encoding="utf-8")

    result = asyncio.run(
        handlers.read_file(
            ReadFileArguments(path="value.py", start_line=2, end_line=3),
            run,
        )
    )

    assert isinstance(result, ReadFileResult)
    assert result.content == "two\nthree\n"
    assert result.path == "value.py"
    assert result.start_line == 2
    assert result.end_line == 3
    assert result.truncated is False
    assert result.made_progress is True


def test_read_file_defaults_to_at_most_500_lines(tmp_path: Path) -> None:
    handlers, run, repo = handlers_for(tmp_path)
    (repo / "value.py").write_text(
        "".join(f"line_{index} = {index}\n" for index in range(1, 502)),
        encoding="utf-8",
    )

    result = asyncio.run(handlers.read_file(ReadFileArguments(path="value.py"), run))

    assert result.start_line == 1
    assert result.end_line == 500
    assert "line_500" in result.content
    assert "line_501" not in result.content


def test_file_handlers_reject_escape_before_opening(tmp_path: Path) -> None:
    handlers, run, repo = handlers_for(tmp_path)
    outside = tmp_path / "outside.py"
    outside.write_text("secret\n", encoding="utf-8")

    with pytest.raises(WorkspaceEscape):
        asyncio.run(
            handlers.read_file(
                ReadFileArguments(path="../outside.py", end_line=1),
                run,
            )
        )

    assert repo.exists()
