from pathlib import Path

from codeturn.adapters.workspace.handles import WorkspaceHandleStore
from codeturn.adapters.workspace.paths import WorkspacePathGuard
from codeturn.domain.base import DomainModel
from codeturn.domain.errors import WorkspaceEscape
from codeturn.domain.tooling import ToolExecutionScope
from codeturn.runtime.tools.schemas import (
    CodeMatch,
    FileEntry,
    ListFilesArguments,
    ListFilesResult,
    ReadFileArguments,
    ReadFileResult,
    SearchCodeArguments,
    SearchCodeResult,
)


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
        paths = directory.rglob("*") if arguments.recursive else directory.iterdir()
        entries: list[FileEntry] = []
        for candidate in sorted(paths, key=lambda path: path.as_posix()):
            relative = guard.relative(candidate)
            if not arguments.include_hidden and _hidden(relative):
                continue
            if candidate.is_symlink() or not candidate.is_file():
                continue
            try:
                entries.append(
                    FileEntry(path=relative, size_bytes=candidate.stat().st_size)
                )
            except OSError:
                continue
            if len(entries) >= arguments.max_entries:
                break
        return ListFilesResult(
            summary=f"listed {len(entries)} files",
            entries=tuple(entries),
            truncated=len(entries) >= arguments.max_entries,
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
            except (OSError, UnicodeDecodeError):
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
    return any(
        part.startswith(".") and part not in {".", ".."}
        for part in Path(relative).parts
    )
