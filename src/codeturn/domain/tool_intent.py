import hashlib
import json
import posixpath
from collections.abc import Iterable, Sequence
from typing import Any, cast

from pydantic import Field

from codeturn.domain.base import DomainModel


class CanonicalToolIntent(DomainModel):
    tool_name: str = Field(min_length=1, max_length=128)
    intent_key: str = Field(min_length=1, max_length=512)
    deduplicable: bool
    read_path: str | None = None
    read_range: tuple[int, int] | None = None
    max_results: int | None = None


def canonical_tool_intent(
    tool_name: str,
    arguments: dict[str, Any],
) -> CanonicalToolIntent:
    normalized: dict[str, object]
    read_path: str | None = None
    read_range: tuple[int, int] | None = None
    max_results: int | None = None
    deduplicable = True

    if tool_name == "search_code":
        normalized = {
            "query": _query(arguments.get("query"), arguments.get("case_sensitive")),
            "path": _path(arguments.get("path"), default="."),
            "glob": _pattern(arguments.get("glob"), default="**/*.py"),
            "case_sensitive": arguments.get("case_sensitive") is True,
        }
        max_results = _integer(arguments.get("max_results"))
    elif tool_name == "search_repository":
        normalized = {
            "query": _query(arguments.get("query"), False),
            "paths": tuple(
                sorted(
                    {
                        _path(value)
                        for value in _strings(arguments.get("paths"))
                        if _path(value)
                    }
                )
            ),
            "language": _text(arguments.get("language")).casefold() or None,
            "include_tests": arguments.get("include_tests") is not False,
        }
        max_results = _integer(arguments.get("limit"))
    elif tool_name == "read_file":
        read_path = _path(arguments.get("path"))
        start = max(_integer(arguments.get("start_line")) or 1, 1)
        raw_end = _integer(arguments.get("end_line"))
        end = max(raw_end or start + 499, start)
        read_range = (start, end)
        normalized = {"path": read_path}
    elif tool_name == "list_files":
        normalized = {
            "path": _path(arguments.get("path"), default="."),
            "depth": max(_integer(arguments.get("depth")) or 1, 1),
            "recursive": arguments.get("recursive") is True,
            "include_hidden": arguments.get("include_hidden") is True,
        }
        max_results = _integer(arguments.get("max_entries"))
    elif tool_name == "glob":
        normalized = {"pattern": _pattern(arguments.get("pattern"))}
        max_results = _integer(arguments.get("max_results"))
    elif tool_name == "repository_overview":
        normalized = {}
        max_results = _integer(arguments.get("max_entries"))
    elif tool_name == "run_tests":
        normalized = {
            "targets": tuple(
                sorted(
                    {
                        value.strip()
                        for value in _strings(arguments.get("targets"))
                        if value.strip()
                    }
                )
            )
        }
    elif tool_name == "git_diff":
        normalized = {
            "paths": tuple(
                sorted(
                    {
                        _path(value)
                        for value in _strings(arguments.get("paths"))
                        if _path(value)
                    }
                )
            ),
            "context_lines": _integer(arguments.get("context_lines")),
            "include_untracked": arguments.get("include_untracked") is True,
        }
    elif tool_name == "apply_patch":
        normalized = {
            "patch_sha256": hashlib.sha256(
                _text(arguments.get("unified_diff")).encode("utf-8")
            ).hexdigest()
        }
        deduplicable = False
    else:
        canonical_arguments = _canonical_value(arguments)
        normalized = (
            cast(dict[str, object], canonical_arguments)
            if isinstance(canonical_arguments, dict)
            else {}
        )
        deduplicable = False

    encoded = json.dumps(
        {"tool_name": tool_name, "arguments": normalized},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return CanonicalToolIntent(
        tool_name=tool_name,
        intent_key=f"{tool_name}:{hashlib.sha256(encoded.encode('utf-8')).hexdigest()}",
        deduplicable=deduplicable,
        read_path=read_path,
        read_range=read_range,
        max_results=max_results,
    )


def merge_line_ranges(ranges: Iterable[tuple[int, int]]) -> tuple[tuple[int, int], ...]:
    ordered = sorted((max(start, 1), max(end, start)) for start, end in ranges)
    merged: list[tuple[int, int]] = []
    for start, end in ordered:
        if not merged or start > merged[-1][1] + 1:
            merged.append((start, end))
            continue
        previous_start, previous_end = merged[-1]
        merged[-1] = (previous_start, max(previous_end, end))
    return tuple(merged)


def range_is_covered(
    start: int,
    end: int,
    ranges: Sequence[tuple[int, int]],
) -> bool:
    return any(
        covered_start <= start and end <= covered_end
        for covered_start, covered_end in ranges
    )


def _path(value: object, *, default: str = "") -> str:
    normalized = _text(value).replace("\\", "/").strip()
    if not normalized:
        return default
    normalized = posixpath.normpath(normalized)
    return "." if normalized in {"", "./"} else normalized.removeprefix("./")


def _pattern(value: object, *, default: str = "") -> str:
    normalized = _text(value).replace("\\", "/").strip()
    return normalized or default


def _query(value: object, case_sensitive: object) -> str:
    query = " ".join(_text(value).split())
    return query if case_sensitive is True else query.casefold()


def _strings(value: object) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)):
        return ()
    items = cast(list[object] | tuple[object, ...], value)
    return tuple(item for item in items if isinstance(item, str))


def _text(value: object) -> str:
    return value if isinstance(value, str) else ""


def _integer(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _canonical_value(value: object) -> object:
    if isinstance(value, dict):
        items = cast(dict[object, object], value)
        return {
            str(key): _canonical_value(item)
            for key, item in sorted(items.items(), key=lambda pair: str(pair[0]))
        }
    if isinstance(value, list):
        return [_canonical_value(item) for item in cast(list[object], value)]
    if isinstance(value, tuple):
        return [_canonical_value(item) for item in cast(tuple[object, ...], value)]
    return value
