import json
from collections.abc import Callable
from typing import Any, cast

from codeturn.domain.base import DomainModel
from codeturn.runtime.tools.schemas import (
    ApplyPatchResult,
    GitDiffResult,
    GlobResult,
    ListFilesResult,
    ReadFileResult,
    RepositoryOverviewResult,
    RunTestsResult,
    SearchCodeResult,
    SearchRepositoryResult,
    ToolResultBase,
)

ModelView = dict[str, Any]
ModelViewProjector = Callable[[ToolResultBase, DomainModel, int], ModelView]


def project_list_files(
    result: ToolResultBase,
    arguments: DomainModel,
    max_chars: int,
) -> ModelView:
    if not isinstance(result, ListFilesResult):
        return _generic(result, max_chars)
    entries = [entry.model_dump(mode="json") for entry in result.entries]
    selected, omitted = _bounded_items(entries, max_chars - 1_000)
    return {
        **_base(result),
        "path": getattr(arguments, "path", "."),
        "depth": getattr(arguments, "depth", 1),
        "recursive": getattr(arguments, "recursive", False),
        "entry_count": len(entries),
        "entries": selected,
        "truncated": result.truncated or omitted > 0,
        "omitted_entries": omitted,
    }


def project_glob(
    result: ToolResultBase,
    arguments: DomainModel,
    max_chars: int,
) -> ModelView:
    if not isinstance(result, GlobResult):
        return _generic(result, max_chars)
    paths, omitted = _bounded_items(list(result.paths), max_chars - 1_000)
    return {
        **_base(result),
        "pattern": getattr(arguments, "pattern", ""),
        "path_count": len(result.paths),
        "paths": paths,
        "truncated": result.truncated or omitted > 0,
        "omitted_paths": omitted,
    }


def project_repository_overview(
    result: ToolResultBase,
    arguments: DomainModel,
    max_chars: int,
) -> ModelView:
    _ = arguments
    if not isinstance(result, RepositoryOverviewResult):
        return _generic(result, max_chars)
    top_level, omitted_roots = _bounded_items(
        list(result.top_level),
        max_chars // 2,
    )
    entry_files, omitted_entries = _bounded_items(
        list(result.entry_files),
        max(max_chars // 4, 256),
    )
    return {
        **_base(result),
        "top_level": top_level,
        "entry_files": entry_files,
        "file_types": dict(result.file_types),
        "total_files": result.total_files,
        "truncated": (
            result.truncated
            or omitted_roots > 0
            or omitted_entries > 0
        ),
        "omitted_top_level": omitted_roots,
        "omitted_entry_files": omitted_entries,
    }


def project_search_code(
    result: ToolResultBase,
    arguments: DomainModel,
    max_chars: int,
) -> ModelView:
    if not isinstance(result, SearchCodeResult):
        return _generic(result, max_chars)
    matches = [match.model_dump(mode="json") for match in result.matches]
    selected, omitted = _bounded_items(matches, max_chars - 1_500)
    return {
        **_base(result),
        "query": getattr(arguments, "query", ""),
        "path": getattr(arguments, "path", "."),
        "glob": getattr(arguments, "glob", "**/*.py"),
        "match_count": len(matches),
        "matches": selected,
        "truncated": result.truncated or omitted > 0,
        "omitted_matches": omitted,
    }


def project_search_repository(
    result: ToolResultBase,
    arguments: DomainModel,
    max_chars: int,
) -> ModelView:
    if not isinstance(result, SearchRepositoryResult):
        return _generic(result, max_chars)
    hits = [hit.model_dump(mode="json") for hit in result.hits]
    selected, omitted = _bounded_items(hits, max_chars - 2_000)
    return {
        **_base(result),
        "query": result.query,
        "strategy": result.strategy,
        "degraded": result.degraded,
        "no_result": result.no_result,
        "missing_channels": list(result.missing_channels),
        "hit_count": len(hits),
        "hits": selected,
        "truncated": result.truncated or omitted > 0,
        "omitted_hits": omitted,
        "requested_limit": getattr(arguments, "limit", None),
    }


def project_read_file(
    result: ToolResultBase,
    arguments: DomainModel,
    max_chars: int,
) -> ModelView:
    _ = arguments
    if not isinstance(result, ReadFileResult):
        return _generic(result, max_chars)
    content, consumed_lines, content_truncated = _bounded_block(
        result.content,
        max(max_chars - 500, 128),
    )
    next_start_line = result.start_line + consumed_lines
    return {
        **_base(result),
        "path": result.path,
        "start_line": result.start_line,
        "end_line": result.end_line,
        "content": content,
        "truncated": result.truncated or content_truncated,
        "next_start_line": next_start_line,
    }


def project_git_diff(
    result: ToolResultBase,
    arguments: DomainModel,
    max_chars: int,
) -> ModelView:
    if not isinstance(result, GitDiffResult):
        return _generic(result, max_chars)
    diff, diff_truncated = _truncate_text(
        result.diff,
        max(max_chars - 1_000, 128),
    )
    return {
        **_base(result),
        "paths": list(getattr(arguments, "paths", ())),
        "changed_files": result.changed_files,
        "diff": diff,
        "truncated": result.truncated or diff_truncated,
    }


def project_apply_patch(
    result: ToolResultBase,
    arguments: DomainModel,
    max_chars: int,
) -> ModelView:
    _ = max_chars
    if not isinstance(result, ApplyPatchResult):
        return _generic(result, max_chars)
    diff_preview, diff_truncated = _truncate_text(
        getattr(arguments, "unified_diff", ""),
        max(max_chars - 1_000, 128),
    )
    return {
        **_base(result),
        "changed_paths": list(result.changed_paths),
        "patch_sha256": result.patch_sha256,
        "bytes_applied": result.bytes_applied,
        "diff_preview": diff_preview,
        "truncated": result.truncated or diff_truncated,
    }


def project_run_tests(
    result: ToolResultBase,
    arguments: DomainModel,
    max_chars: int,
) -> ModelView:
    if not isinstance(result, RunTestsResult):
        return _generic(result, max_chars)
    stdout, stdout_truncated = _truncate_text(
        result.stdout_summary,
        max(max_chars // 2 - 500, 128),
    )
    stderr, stderr_truncated = _truncate_text(
        result.stderr_summary,
        max(max_chars // 2 - 500, 128),
    )
    return {
        **_base(result),
        "command": list(result.command),
        "targets": list(getattr(arguments, "targets", ())),
        "exit_code": result.exit_code,
        "timed_out": result.timed_out,
        "tests_passed": result.tests_passed,
        "tests_failed": result.tests_failed,
        "failed_tests": list(result.failed_tests),
        "stdout": stdout,
        "stderr": stderr,
        "artifact_refs": [str(value) for value in result.artifact_ids],
        "truncated": (
            result.truncated
            or stdout_truncated
            or stderr_truncated
        ),
    }


def legacy_model_view(
    tool_name: str,
    observation: dict[str, Any],
    *,
    max_chars: int = 16_000,
) -> ModelView:
    data = observation.get("structured_data")
    structured: dict[str, Any] = (
        cast(dict[str, Any], data) if isinstance(data, dict) else {}
    )
    summary = observation.get("summary")
    base: ModelView = {
        "schema_version": "tool-view-v1",
        "summary": summary if isinstance(summary, str) else tool_name,
        "untrusted": True,
    }
    if tool_name == "read_file":
        content = structured.get("content")
        if isinstance(content, str):
            bounded, consumed, truncated = _bounded_block(
                content,
                max(max_chars - 500, 128),
            )
            start = structured.get("start_line")
            return {
                **base,
                "path": structured.get("path", ""),
                "start_line": start,
                "end_line": structured.get("end_line"),
                "content": bounded,
                "truncated": bool(observation.get("truncated")) or truncated,
                "next_start_line": (
                    (start if isinstance(start, int) else 1) + consumed
                ),
            }
    if tool_name == "search_code":
        matches = structured.get("matches")
        selected, omitted = _bounded_items(
            cast(list[Any], matches) if isinstance(matches, list) else [],
            max_chars - 500,
        )
        return {
            **base,
            "matches": selected,
            "truncated": bool(observation.get("truncated")) or omitted > 0,
            "omitted_matches": omitted,
        }
    if tool_name == "run_tests":
        return {
            **base,
            "command": structured.get("command", []),
            "exit_code": structured.get("exit_code"),
            "failed_tests": structured.get("failed_tests", []),
            "stdout": structured.get("stdout_summary", ""),
            "stderr": structured.get("stderr_summary", ""),
            "truncated": bool(observation.get("truncated")),
        }
    encoded = json.dumps(structured, ensure_ascii=False, sort_keys=True)
    preview, truncated = _truncate_text(encoded, max(max_chars - 500, 128))
    return {
        **base,
        "structured_data_preview": preview,
        "truncated": bool(observation.get("truncated")) or truncated,
    }


def _base(result: ToolResultBase) -> ModelView:
    return {
        "schema_version": "tool-view-v1",
        "summary": result.summary,
        "untrusted": True,
        "artifact_refs": [str(value) for value in result.artifact_ids],
    }


def _generic(result: ToolResultBase, max_chars: int) -> ModelView:
    payload = result.model_dump(mode="json")
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    preview, truncated = _truncate_text(encoded, max(max_chars - 200, 128))
    return {
        "schema_version": "tool-view-v1",
        "summary": result.summary,
        "untrusted": True,
        "payload_preview": preview,
        "truncated": result.truncated or truncated,
        "artifact_refs": [str(value) for value in result.artifact_ids],
    }


def _bounded_block(value: str, max_chars: int) -> tuple[str, int, bool]:
    lines = value.splitlines()
    selected: list[str] = []
    used = 0
    for line in lines:
        cost = len(line) + (1 if selected else 0)
        if used + cost > max_chars:
            break
        selected.append(line)
        used += cost
    if not selected and lines:
        preview, _ = _truncate_text(lines[0], max_chars)
        return preview, 1, True
    return "\n".join(selected), len(selected), len(selected) < len(lines)


def _bounded_items(values: list[Any], max_chars: int) -> tuple[list[Any], int]:
    selected: list[Any] = []
    used = 0
    for value in values:
        cost = len(json.dumps(value, ensure_ascii=False, sort_keys=True)) + 1
        if selected and used + cost > max_chars:
            break
        selected.append(value)
        used += cost
    return selected, max(len(values) - len(selected), 0)


def _truncate_text(value: str, max_chars: int) -> tuple[str, bool]:
    if len(value) <= max_chars:
        return value, False
    return value[:max_chars], True
