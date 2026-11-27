import pytest
from pydantic import ValidationError

from repairpilot.runtime.tools.schemas import (
    ApplyPatchArguments,
    GitDiffArguments,
    ReadFileArguments,
    RunTestsArguments,
    SearchCodeArguments,
)


def test_read_file_rejects_more_than_500_lines() -> None:
    with pytest.raises(ValidationError):
        ReadFileArguments(path="src/a.py", start_line=1, end_line=502)


def test_run_tests_has_no_free_form_command() -> None:
    with pytest.raises(ValidationError):
        RunTestsArguments.model_validate({"command": "rm -rf /"})


def test_apply_patch_rejects_extra_path_field() -> None:
    with pytest.raises(ValidationError):
        ApplyPatchArguments.model_validate({"unified_diff": "--- a\n+++ b\n", "path": "../outside"})


def test_search_and_git_diff_bounds() -> None:
    with pytest.raises(ValidationError):
        SearchCodeArguments(query="x", max_results=201)
    with pytest.raises(ValidationError):
        GitDiffArguments(context_lines=11)
