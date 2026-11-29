from typing import Any, cast

from pydantic import JsonValue

from repairpilot.runtime.tools.catalog import ToolDefinition
from repairpilot.runtime.tools.schemas import (
    ApplyPatchArguments,
    GitDiffArguments,
    ListFilesArguments,
    ReadFileArguments,
    RunTestsArguments,
    SearchCodeArguments,
)

_MAX_PREVIEW_PATHS = 50
_MAX_PREVIEW_TARGETS = 16


def approval_arguments_preview(
    definition: ToolDefinition,
    arguments: Any,
) -> dict[str, JsonValue]:
    if definition.name == "apply_patch" and isinstance(arguments, ApplyPatchArguments):
        paths, omitted = _patch_paths(arguments.unified_diff)
        return {
            "changed_paths": cast(list[JsonValue], paths),
            "patch_bytes": len(arguments.unified_diff.encode("utf-8")),
            "paths_truncated": omitted,
        }
    if definition.name == "run_tests" and isinstance(arguments, RunTestsArguments):
        return {
            "targets": list(arguments.targets[:_MAX_PREVIEW_TARGETS]),
            "timeout_seconds": arguments.timeout_seconds,
        }
    if definition.name == "read_file" and isinstance(arguments, ReadFileArguments):
        return {
            "path": arguments.path,
            "start_line": arguments.start_line,
            "end_line": arguments.end_line,
        }
    if definition.name == "list_files" and isinstance(arguments, ListFilesArguments):
        return {
            "path": arguments.path,
            "recursive": arguments.recursive,
            "max_entries": arguments.max_entries,
        }
    if definition.name == "search_code" and isinstance(arguments, SearchCodeArguments):
        return {
            "query": arguments.query,
            "path": arguments.path,
            "glob": arguments.glob,
            "max_results": arguments.max_results,
        }
    if definition.name == "git_diff" and isinstance(arguments, GitDiffArguments):
        return {
            "paths": list(arguments.paths[:_MAX_PREVIEW_PATHS]),
            "context_lines": arguments.context_lines,
            "include_untracked": arguments.include_untracked,
        }
    return {}


def _patch_paths(unified_diff: str) -> tuple[list[str], bool]:
    changed: set[str] = set()
    omitted = False
    for line in unified_diff.splitlines():
        if line.startswith("+++ "):
            raw = line[4:].strip()
        elif line.startswith("--- "):
            raw = line[4:].strip()
        else:
            continue
        if raw == "/dev/null":
            continue
        value = raw.removeprefix("a/").removeprefix("b/")
        if not _safe_relative_path(value):
            omitted = True
            continue
        changed.add(value)
    ordered = sorted(changed)
    return ordered[:_MAX_PREVIEW_PATHS], omitted or len(ordered) > _MAX_PREVIEW_PATHS


def _safe_relative_path(value: str) -> bool:
    if not value or len(value) > 1_024:
        return False
    if value.startswith(("/", "\\")) or "\\" in value or ":" in value:
        return False
    return all(part and part != ".." for part in value.split("/"))
