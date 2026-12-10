from pathlib import Path

from codeturn.adapters.workspace.handles import WorkspaceHandleStore
from codeturn.adapters.workspace.paths import WorkspacePathGuard
from codeturn.domain.base import DomainModel
from codeturn.domain.errors import WorkspaceEscape
from codeturn.domain.tooling import ToolExecutionScope
from codeturn.runtime.tools.schemas import (
    CodeMatch,
    FileEntry,
    GlobArguments,
    GlobResult,
    ListFilesArguments,
    ListFilesResult,
    ReadFileArguments,
    ReadFileResult,
    RepositoryOverviewArguments,
    RepositoryOverviewResult,
    SearchCodeArguments,
    SearchCodeResult,
)

_ENTRY_FILE_NAMES = frozenset(
    {
        "README",
        "README.md",
        "README.rst",
        "pyproject.toml",
        "package.json",
        "Cargo.toml",
        "go.mod",
        "pom.xml",
        "build.gradle",
        "compose.yaml",
        "docker-compose.yml",
    }
)
_EXTENSION_LANGUAGES = {
    ".py": "Python",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".go": "Go",
    ".rs": "Rust",
    ".java": "Java",
    ".kt": "Kotlin",
    ".cs": "C#",
    ".md": "Markdown",
    ".toml": "TOML",
    ".json": "JSON",
    ".yaml": "YAML",
    ".yml": "YAML",
}


class WorkspaceFileHandlers:
    def __init__(self, handles: WorkspaceHandleStore) -> None:
        self._handles = handles

    async def list_files(
        self,
        arguments: DomainModel,
        scope: ToolExecutionScope,
    ) -> ListFilesResult:
        if not isinstance(arguments, ListFilesArguments) or scope.workspace_ref is None:
            raise WorkspaceEscape("workspace is unavailable")
        guard = self._guard(scope)
        directory = guard.resolve_directory(arguments.path)
        paths = directory.rglob("*")
        entries: list[FileEntry] = []
        for candidate in sorted(paths, key=lambda path: path.as_posix()):
            relative = guard.relative(candidate)
            relative_parts = Path(relative).parts
            if not arguments.include_hidden and _hidden(relative):
                continue
            if not arguments.recursive and len(relative_parts) > arguments.depth:
                continue
            if candidate.is_symlink() or not candidate.is_file():
                continue
            try:
                entries.append(FileEntry(path=relative, size_bytes=candidate.stat().st_size))
            except OSError:
                continue
            if len(entries) >= arguments.max_entries:
                break
        return ListFilesResult(
            summary=f"listed {len(entries)} files",
            entries=tuple(entries),
            truncated=len(entries) >= arguments.max_entries,
        )

    async def glob(
        self,
        arguments: DomainModel,
        scope: ToolExecutionScope,
    ) -> GlobResult:
        if not isinstance(arguments, GlobArguments) or scope.workspace_ref is None:
            raise WorkspaceEscape("workspace is unavailable")
        guard = self._guard(scope)
        root = guard.resolve_directory(".")
        pattern = guard.validate_glob(arguments.pattern)
        paths: list[str] = []
        for candidate in sorted(root.glob(pattern), key=lambda path: path.as_posix()):
            if candidate.is_symlink() or not candidate.is_file():
                continue
            relative = guard.relative(candidate)
            if _hidden(relative):
                continue
            paths.append(relative)
            if len(paths) >= arguments.max_results:
                break
        return GlobResult(
            summary=f"matched {len(paths)} files",
            paths=tuple(paths),
            truncated=len(paths) >= arguments.max_results,
        )

    async def repository_overview(
        self,
        arguments: DomainModel,
        scope: ToolExecutionScope,
    ) -> RepositoryOverviewResult:
        if (
            not isinstance(arguments, RepositoryOverviewArguments)
            or scope.workspace_ref is None
        ):
            raise WorkspaceEscape("workspace is unavailable")
        guard = self._guard(scope)
        root = guard.resolve_directory(".")
        top_level = sorted(
            (
                guard.relative(path)
                for path in root.iterdir()
                if not path.is_symlink()
                and not _hidden(guard.relative(path))
                and (path.is_file() or path.is_dir())
            ),
            key=str,
        )[: arguments.max_entries]
        files = [
            path
            for path in root.rglob("*")
            if path.is_file()
            and not path.is_symlink()
            and not _hidden(guard.relative(path))
        ]
        file_types: dict[str, int] = {}
        for path in files:
            language = _EXTENSION_LANGUAGES.get(path.suffix.casefold())
            if language is not None:
                file_types[language] = file_types.get(language, 0) + 1
        return RepositoryOverviewResult(
            summary=f"found {len(files)} files across {len(top_level)} top-level entries",
            top_level=tuple(top_level),
            entry_files=tuple(name for name in top_level if name in _ENTRY_FILE_NAMES),
            file_types=dict(sorted(file_types.items())),
            total_files=len(files),
            truncated=len(top_level) >= arguments.max_entries,
        )

    async def search_code(
        self,
        arguments: DomainModel,
        scope: ToolExecutionScope,
    ) -> SearchCodeResult:
        if not isinstance(arguments, SearchCodeArguments) or scope.workspace_ref is None:
            raise WorkspaceEscape("workspace is unavailable")
        guard = self._guard(scope)
        root = guard.resolve_directory(arguments.path)
        pattern = guard.validate_glob(arguments.glob)
        needle = arguments.query if arguments.case_sensitive else arguments.query.casefold()
        matches: list[CodeMatch] = []
        for candidate in sorted(root.glob(pattern), key=lambda path: path.as_posix()):
            if candidate.is_symlink() or not candidate.is_file():
                continue
            relative = guard.relative(candidate)
            if _hidden(relative):
                continue
            try:
                content = candidate.read_text(encoding="utf-8")
            except OSError, UnicodeDecodeError:
                continue
            for line_number, line in enumerate(content.splitlines(), start=1):
                haystack = line if arguments.case_sensitive else line.casefold()
                if needle in haystack:
                    matches.append(
                        CodeMatch(
                            path=relative,
                            line=line_number,
                            preview=line[:500],
                        )
                    )
                    if len(matches) >= arguments.max_results:
                        return SearchCodeResult(
                            summary=f"found {len(matches)} matching lines",
                            matches=tuple(matches),
                            truncated=True,
                        )
        return SearchCodeResult(
            summary=f"found {len(matches)} matching lines",
            matches=tuple(matches),
        )

    async def read_file(
        self,
        arguments: DomainModel,
        scope: ToolExecutionScope,
    ) -> ReadFileResult:
        if not isinstance(arguments, ReadFileArguments) or scope.workspace_ref is None:
            raise WorkspaceEscape("workspace is unavailable")
        guard = self._guard(scope)
        path = guard.resolve_file(arguments.path)
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise WorkspaceEscape("file cannot be read") from exc
        lines = text.splitlines()
        end_line = arguments.end_line or min(
            len(lines),
            arguments.start_line + 499,
        )
        selected = lines[arguments.start_line - 1 : end_line]
        content = "\n".join(selected)
        return ReadFileResult(
            summary=f"read {len(selected)} lines from {arguments.path}",
            path=arguments.path,
            start_line=arguments.start_line,
            end_line=min(end_line, max(len(lines), 1)),
            content=content,
            truncated=end_line < len(lines),
            made_progress=True,
        )

    def _guard(self, scope: ToolExecutionScope) -> WorkspacePathGuard:
        assert scope.workspace_ref is not None
        handle = self._handles.get(scope.workspace_ref.workspace_id)
        return WorkspacePathGuard(handle.repo_root, scope.allowed_paths)


def _hidden(relative: str) -> bool:
    return any(part.startswith(".") and part not in {".", ".."} for part in Path(relative).parts)
