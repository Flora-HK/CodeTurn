import ast
import hashlib
from collections import defaultdict
from pathlib import Path

from codeturn.domain.extensions import (
    RepositoryChunk,
    RepositoryMap,
    RepositoryMapFile,
    RepositoryMapSymbol,
    RepositoryScanResult,
)
from codeturn.domain.workspace import WorkspaceRef


class RepositoryMapBuilder:
    def __init__(
        self,
        *,
        max_tokens: int = 1_500,
        chunker_version: str = "chunker-v1",
        map_format_version: str = "map-v1",
    ) -> None:
        self._max_tokens = max_tokens
        self._chunker_version = chunker_version
        self._map_format_version = map_format_version

    def build(
        self,
        workspace: WorkspaceRef,
        scan: RepositoryScanResult,
        chunks: tuple[RepositoryChunk, ...],
    ) -> RepositoryMap:
        by_path: dict[str, list[RepositoryChunk]] = defaultdict(list)
        for chunk in chunks:
            by_path[chunk.path].append(chunk)
        test_paths = tuple(item.path for item in scan.files if item.is_test)
        files: list[RepositoryMapFile] = []
        estimated = 0
        truncated = False
        for item in scan.files:
            path_chunks = by_path.get(item.path, [])
            symbols = _symbols(path_chunks)
            imports = _imports(path_chunks)
            related_tests = _related_tests(item.path, test_paths) if not item.is_test else ()
            candidate = RepositoryMapFile(
                path=item.path,
                language=item.language,
                size_bytes=item.size_bytes,
                symbols=symbols,
                imports=imports,
                is_test=item.is_test,
                related_tests=related_tests,
            )
            cost = _estimated_file_tokens(candidate)
            if files and estimated + cost > self._max_tokens:
                truncated = True
                break
            if not files and cost > self._max_tokens:
                truncated = True
                break
            files.append(candidate)
            estimated += cost
        index_id = _index_id(workspace, scan.manifest_sha256, self._chunker_version)
        return RepositoryMap(
            index_id=index_id,
            workspace_id=workspace.workspace_id,
            base_commit=workspace.base_commit,
            manifest_sha256=scan.manifest_sha256,
            files=tuple(files),
            omitted_files=len(scan.files) - len(files),
            excluded_by_reason=scan.excluded_by_reason,
            truncated=truncated or scan.truncated or len(files) < len(scan.files),
            estimated_tokens=estimated,
            chunker_version=self._chunker_version,
            map_format_version=self._map_format_version,
        )


def _symbols(chunks: list[RepositoryChunk]) -> tuple[RepositoryMapSymbol, ...]:
    symbols: dict[str, RepositoryMapSymbol] = {}
    for chunk in chunks:
        if chunk.symbol is None:
            continue
        previous = symbols.get(chunk.symbol)
        if previous is None:
            symbols[chunk.symbol] = RepositoryMapSymbol(
                name=chunk.symbol,
                kind=chunk.symbol_kind,
                start_line=chunk.start_line,
                end_line=chunk.end_line,
            )
        else:
            symbols[chunk.symbol] = previous.model_copy(
                update={
                    "start_line": min(previous.start_line, chunk.start_line),
                    "end_line": max(previous.end_line, chunk.end_line),
                }
            )
    return tuple(symbols.values())[:200]


def _imports(chunks: list[RepositoryChunk]) -> tuple[str, ...]:
    imports: set[str] = set()
    for chunk in chunks:
        if chunk.language == "python":
            try:
                tree = ast.parse(chunk.content)
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    imports.update(alias.name for alias in node.names)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    imports.update(f"{node.module}.{alias.name}" for alias in node.names)
        elif chunk.language in {"javascript", "typescript", "tsx"}:
            for line in chunk.content.splitlines():
                stripped = line.strip()
                if stripped.startswith("import "):
                    imports.add(stripped[:500])
    return tuple(sorted(imports))[:200]


def _related_tests(path: str, test_paths: tuple[str, ...]) -> tuple[str, ...]:
    stem = Path(path).stem.casefold()
    if stem.startswith("test_") or stem.endswith("_test"):
        return ()
    expected = {f"test_{stem}", f"{stem}_test", f"{stem}.test", f"{stem}.spec"}
    related = tuple(
        candidate
        for candidate in test_paths
        if Path(candidate).stem.casefold() in expected
    )
    return related[:100]


def _estimated_file_tokens(file: RepositoryMapFile) -> int:
    names = [file.path, *(symbol.name for symbol in file.symbols), *file.imports]
    names.extend(file.related_tests)
    return 5 + (sum(len(value) for value in names) + 3) // 4


def _index_id(workspace: WorkspaceRef, manifest_sha256: str, chunker_version: str) -> str:
    payload = (
        f"{workspace.workspace_id}\0{workspace.base_commit}\0"
        f"{manifest_sha256}\0{chunker_version}"
    ).encode()
    return hashlib.sha256(payload).hexdigest()[:32]
