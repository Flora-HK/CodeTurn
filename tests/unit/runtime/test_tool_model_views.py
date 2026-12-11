import asyncio
from uuid import UUID

from codeturn.domain.decision import CallToolDecision
from codeturn.domain.extensions import RepositorySearchHit
from codeturn.domain.tooling import ToolExecutionScope
from codeturn.runtime.tools.projections import (
    project_apply_patch,
    project_git_diff,
    project_glob,
    project_list_files,
    project_read_file,
    project_repository_overview,
    project_run_tests,
    project_search_code,
    project_search_repository,
)
from codeturn.runtime.tools.registry import DEFAULT_TOOL_DEFINITIONS, ToolRuntime
from codeturn.runtime.tools.schemas import (
    ApplyPatchArguments,
    ApplyPatchResult,
    CodeMatch,
    FileEntry,
    GitDiffArguments,
    GitDiffResult,
    GlobArguments,
    GlobResult,
    ListFilesArguments,
    ListFilesResult,
    ReadFileArguments,
    ReadFileResult,
    RepositoryOverviewArguments,
    RepositoryOverviewResult,
    RunTestsArguments,
    RunTestsResult,
    SearchCodeArguments,
    SearchCodeResult,
    SearchRepositoryArguments,
    SearchRepositoryResult,
)


def test_every_default_tool_declares_a_model_view_projector() -> None:
    for definition in DEFAULT_TOOL_DEFINITIONS:
        assert definition.model_view_projector is not None
        assert definition.max_model_view_chars > 0


def test_read_file_model_view_contains_content_and_continuation() -> None:
    result = ReadFileResult(
        summary="read README",
        path="README.md",
        start_line=1,
        end_line=30,
        content="\n".join(f"README line {line}" for line in range(1, 31)),
        truncated=True,
    )

    view = project_read_file(
        result,
        ReadFileArguments(path="README.md"),
        180,
    )

    assert view["path"] == "README.md"
    assert "README line 1" in str(view["content"])
    assert view["truncated"] is True
    assert view["next_start_line"] > 1
    assert "README line 30" not in str(view["content"])


def test_search_code_model_view_contains_hit_previews() -> None:
    result = SearchCodeResult(
        summary="found matches",
        matches=(
            CodeMatch(path="src/app.py", line=12, preview="repairpilot = value"),
            CodeMatch(path="src/other.py", line=20, preview="repairpilot_client()"),
        ),
    )

    view = project_search_code(
        result,
        SearchCodeArguments(query="repairpilot"),
        10_000,
    )

    assert view["query"] == "repairpilot"
    assert view["match_count"] == 2
    assert view["matches"][0]["preview"] == "repairpilot = value"


def test_run_tests_model_view_contains_failure_output() -> None:
    result = RunTestsResult(
        summary="tests failed",
        command=("pytest", "tests/test_app.py"),
        exit_code=1,
        timed_out=False,
        tests_passed=2,
        tests_failed=1,
        stdout_summary="FAILED tests/test_app.py::test_parser",
        stderr_summary="AssertionError: expected 42",
        artifact_ids=(UUID(int=91_001),),
    )

    view = project_run_tests(
        result,
        RunTestsArguments(targets=("tests/test_app.py",)),
        10_000,
    )

    assert view["exit_code"] == 1
    assert "FAILED tests/test_app.py" in str(view["stdout"])
    assert "AssertionError" in str(view["stderr"])
    assert view["artifact_refs"] == [str(UUID(int=91_001))]


def test_tool_runtime_persists_model_view_in_observation() -> None:
    async def handler(arguments, scope):
        _ = arguments, scope
        return ReadFileResult(
            summary="read README",
            path="README.md",
            start_line=1,
            end_line=2,
            content="# CodeTurn\nRepository guide.",
        )

    async def scenario() -> None:
        runtime = ToolRuntime(handlers={"read_file": handler})
        scope = ToolExecutionScope(
            session_id=UUID(int=91_010),
            turn_id=UUID(int=91_011),
            tool_call_id=UUID(int=91_012),
        )
        prepared = runtime.prepare(
            CallToolDecision(
                tool_name="read_file",
                arguments={"path": "README.md"},
                reason="Read README",
            ),
            scope,
        )
        observation = await runtime.execute(prepared, scope)

        assert observation.model_view_schema == "tool-view-v1"
        assert observation.model_view["path"] == "README.md"
        assert "# CodeTurn" in observation.model_view["content"]

    asyncio.run(scenario())


def test_structural_search_diff_and_patch_views_contain_usable_payloads() -> None:
    listed = project_list_files(
        ListFilesResult(
            summary="listed files",
            entries=(FileEntry(path="README.md", size_bytes=20),),
        ),
        ListFilesArguments(path="."),
        10_000,
    )
    globbed = project_glob(
        GlobResult(summary="matched files", paths=("README.md",)),
        GlobArguments(pattern="*.md"),
        10_000,
    )
    overview = project_repository_overview(
        RepositoryOverviewResult(
            summary="overview",
            top_level=("src", "README.md"),
            entry_files=("README.md",),
            file_types={"Python": 1},
            total_files=1,
        ),
        RepositoryOverviewArguments(),
        10_000,
    )
    repository_search = project_search_repository(
        SearchRepositoryResult(
            summary="repository search",
            query="parser",
            strategy="hybrid",
            index_id="index-1",
            degraded=False,
            hits=(
                RepositorySearchHit(
                    path="src/parser.py",
                    start_line=10,
                    end_line=20,
                    symbol="parse",
                    preview="def parse(): ...",
                ),
            ),
        ),
        SearchRepositoryArguments(query="parser"),
        10_000,
    )
    diff = project_git_diff(
        GitDiffResult(
            summary="diff",
            diff="diff --git a/README.md b/README.md\n+Repository guide.",
            changed_files=1,
        ),
        GitDiffArguments(paths=("README.md",)),
        10_000,
    )
    patched = project_apply_patch(
        ApplyPatchResult(
            summary="patch applied",
            changed_paths=("README.md",),
            patch_sha256="a" * 64,
            bytes_applied=100,
        ),
        ApplyPatchArguments(
            unified_diff="--- a/README.md\n+++ b/README.md\n+Repository guide."
        ),
        10_000,
    )

    assert listed["entries"][0]["path"] == "README.md"
    assert globbed["paths"] == ["README.md"]
    assert overview["entry_files"] == ["README.md"]
    assert repository_search["hits"][0]["preview"] == "def parse(): ..."
    assert "Repository guide." in diff["diff"]
    assert "Repository guide." in patched["diff_preview"]
