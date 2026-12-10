import ast
import hashlib
import json
from dataclasses import dataclass

import tree_sitter_language_pack

from codeturn.domain.extensions import RepositoryChunk


@dataclass(frozen=True, slots=True)
class RepositoryChunkConfig:
    max_chunk_tokens: int = 450
    overlap_tokens: int = 60


class RepositoryChunker:
    def __init__(self, config: RepositoryChunkConfig | None = None) -> None:
        self._config = config or RepositoryChunkConfig()

    def chunk_file(self, path: str, language: str, source: str) -> tuple[RepositoryChunk, ...]:
        if not source:
            return ()
        lines = source.splitlines()
        is_test = _is_test_path(path)
        if language == "python":
            ranges = _python_ranges(source, len(lines))
        elif language in {"javascript", "typescript", "tsx"}:
            ranges = _tree_sitter_ranges(source, language, len(lines))
        elif language == "markdown":
            ranges = _markdown_ranges(lines)
        else:
            ranges = ((None, None, 1, len(lines)),)
        return tuple(
            chunk
            for symbol, kind, start, end in ranges
            for chunk in self._split_range(
                path,
                language,
                lines,
                symbol=symbol,
                kind=kind,
                start=start,
                end=end,
                is_test=is_test,
            )
        )

    def _split_range(
        self,
        path: str,
        language: str,
        lines: list[str],
        *,
        symbol: str | None,
        kind: str | None,
        start: int,
        end: int,
        is_test: bool,
    ) -> list[RepositoryChunk]:
        if start == end and not lines[start - 1].strip():
            return []
        chunks: list[RepositoryChunk] = []
        current = start
        while current <= end:
            candidate_end = current
            while candidate_end <= end:
                candidate = "\n".join(lines[current - 1 : candidate_end])
                if candidate_end > current and _estimate_tokens(candidate) > (
                    self._config.max_chunk_tokens
                ):
                    candidate_end -= 1
                    break
                candidate_end += 1
            candidate_end = min(max(candidate_end, current), end)
            content = "\n".join(lines[current - 1 : candidate_end])
            chunks.append(
                _make_chunk(
                    path,
                    language,
                    current,
                    candidate_end,
                    symbol,
                    kind or "symbol",
                    content,
                    is_test,
                )
            )
            if candidate_end >= end:
                break
            next_start = candidate_end + 1
            overlap_chars = 0
            overlap_target = self._config.overlap_tokens * 4
            while next_start > current and overlap_chars < overlap_target:
                next_start -= 1
                overlap_chars += len(lines[next_start - 1]) + 1
            if next_start <= current:
                next_start = current + 1
            current = next_start
        return chunks


def _make_chunk(
    path: str,
    language: str,
    start: int,
    end: int,
    symbol: str | None,
    kind: str,
    content: str,
    is_test: bool,
) -> RepositoryChunk:
    content_sha = hashlib.sha256(content.encode("utf-8")).hexdigest()
    identity = json.dumps(
        {
            "path": path,
            "language": language,
            "start": start,
            "end": end,
            "symbol": symbol,
            "content_sha256": content_sha,
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    chunk_sha = hashlib.sha256(identity).hexdigest()
    return RepositoryChunk(
        chunk_id=chunk_sha,
        path=path,
        language=language,
        start_line=start,
        end_line=end,
        symbol=symbol,
        symbol_kind=kind,
        content=content,
        content_sha256=content_sha,
        chunk_sha256=chunk_sha,
        is_test=is_test,
    )


def _python_ranges(
    source: str,
    line_count: int,
) -> tuple[tuple[str | None, str | None, int, int], ...]:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return ((None, None, 1, line_count),)
    symbols: list[tuple[str, str, int, int]] = []

    def visit(node: ast.AST, parents: tuple[str, ...]) -> None:
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            name = ".".join((*parents, node.name))
            kind = (
                "class"
                if isinstance(node, ast.ClassDef)
                else "method"
                if parents
                else "function"
            )
            symbols.append((name, kind, node.lineno, node.end_lineno or node.lineno))
            next_parents = (*parents, node.name)
        else:
            next_parents = parents
        for child in ast.iter_child_nodes(node):
            visit(child, next_parents)

    visit(tree, ())
    top_level_ranges = tuple(
        (
            node.lineno,
            node.end_lineno or node.lineno,
        )
        for node in tree.body
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
    )
    ranges: list[tuple[str | None, str | None, int, int]] = []
    ranges.extend(
        (None, None, start, end)
        for start, end in _gap_ranges(top_level_ranges, line_count)
    )
    ranges.extend((name, kind, start, end) for name, kind, start, end in symbols)
    return _sorted_trimmed_ranges(ranges, source.splitlines())


def _tree_sitter_ranges(
    source: str,
    language: str,
    line_count: int,
) -> tuple[tuple[str | None, str | None, int, int], ...]:
    parser_language = "javascript" if language == "javascript" else "typescript"
    try:
        result = tree_sitter_language_pack.process(
            source,
            tree_sitter_language_pack.ProcessConfig(
                language=parser_language,
                structure=True,
                imports=False,
                exports=False,
            ),
        )
    except Exception:
        return ((None, None, 1, line_count),)
    ranges: list[tuple[str | None, str | None, int, int]] = []
    top_level: list[tuple[int, int]] = []

    def visit(item: object, parents: tuple[str, ...]) -> None:
        name = getattr(item, "name", None)
        span = getattr(item, "span", None)
        kind = getattr(getattr(item, "kind", None), "name", "symbol").casefold()
        if not isinstance(name, str) or span is None:
            return
        start = span.start_line + 1
        end = span.end_line + 1
        qualified = ".".join((*parents, name))
        ranges.append((qualified, kind, start, end))
        if not parents:
            top_level.append((start, end))
        for child in getattr(item, "children", ()):
            visit(child, (*parents, name))

    for item in getattr(result, "structure", ()):
        visit(item, ())
    merged: list[tuple[str | None, str | None, int, int]] = [
        (None, None, start, end)
        for start, end in _gap_ranges(tuple(top_level), line_count)
    ]
    merged.extend(ranges)
    if not merged:
        return ((None, None, 1, line_count),)
    return _sorted_trimmed_ranges(merged, source.splitlines())


def _markdown_ranges(
    lines: list[str],
) -> tuple[tuple[str | None, str | None, int, int], ...]:
    headings: list[tuple[int, str]] = []
    hierarchy: list[tuple[int, str]] = []
    for line_number, line in enumerate(lines, start=1):
        stripped = line.lstrip()
        if not stripped.startswith("#"):
            continue
        level = len(stripped) - len(stripped.lstrip("#"))
        title = stripped[level:].strip()
        if not title or level > 6:
            continue
        hierarchy = [entry for entry in hierarchy if entry[0] < level]
        hierarchy.append((level, title))
        headings.append((line_number, " > ".join(entry[1] for entry in hierarchy)))
    ranges: list[tuple[str | None, str | None, int, int]] = []
    if not headings:
        return ((None, None, 1, len(lines)),)
    if headings[0][0] > 1:
        ranges.append((None, None, 1, headings[0][0] - 1))
    for index, (start, symbol) in enumerate(headings):
        end = headings[index + 1][0] - 1 if index + 1 < len(headings) else len(lines)
        ranges.append((symbol, "heading", start, end))
    return tuple(ranges)


def _gap_ranges(
    ranges: tuple[tuple[int, int], ...],
    line_count: int,
) -> tuple[tuple[int, int], ...]:
    gaps: list[tuple[int, int]] = []
    cursor = 1
    for start, end in sorted(ranges):
        if start > cursor:
            gaps.append((cursor, start - 1))
        cursor = max(cursor, end + 1)
    if cursor <= line_count:
        gaps.append((cursor, line_count))
    return tuple(gaps)


def _sorted_trimmed_ranges(
    ranges: list[tuple[str | None, str | None, int, int]],
    lines: list[str],
) -> tuple[tuple[str | None, str | None, int, int], ...]:
    trimmed: list[tuple[str | None, str | None, int, int]] = []
    for symbol, kind, start, end in ranges:
        if symbol is None:
            while start <= end and not lines[start - 1].strip():
                start += 1
        if start <= end:
            trimmed.append((symbol, kind, start, end))
    return tuple(sorted(trimmed, key=lambda item: (item[2], item[3], item[0] or "")))


def _estimate_tokens(content: str) -> int:
    return max(1, (len(content) + 3) // 4)


def _is_test_path(path: str) -> bool:
    folded = path.casefold()
    name = folded.rsplit("/", 1)[-1]
    return (
        "/tests/" in f"/{folded}"
        or name.startswith("test_")
        or name.endswith(("_test.py", "_test.ts", "_test.tsx", "_test.js", "_test.jsx"))
        or ".test." in name
        or ".spec." in name
    )
