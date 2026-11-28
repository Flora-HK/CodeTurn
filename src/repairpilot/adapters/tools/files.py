import time
from pathlib import Path

from repairpilot.adapters.workspace.handles import WorkspaceHandleStore
from repairpilot.adapters.workspace.paths import WorkspacePathGuard
from repairpilot.domain.base import DomainModel
from repairpilot.domain.run import AgentRun
from repairpilot.runtime.tools.schemas import (
    CodeMatch,
    FileEntry,
    ListFilesArguments,
    ListFilesResult,
    ReadFileArguments,
    ReadFileResult,
    SearchCodeArguments,
    SearchCodeResult,
)

_MAX_SEARCH_FILE_BYTES = 1_000_000
_MAX_READ_FILE_BYTES = 2_000_000
_ALWAYS_HIDDEN = frozenset({".git", ".repairpilot"})


class WorkspaceReadHandlers:
    def __init__(self, handles: WorkspaceHandleStore) -> None:
        self._handles = handles

    async def list_files(
        self,
        arguments: DomainModel,
        run: AgentRun,
    ) -> ListFilesResult:
        started = time.monotonic()
        if not isinstance(arguments, ListFilesArguments):
            raise TypeError("list_files arguments are invalid")
        handle = self._handles.get(run.workspace_ref.workspace_id)
        guard = WorkspacePathGuard(handle.repo_root, run.spec.allowed_paths)
        base = guard.resolve_directory(arguments.path)

        paths = base.rglob("*") if arguments.recursive else base.iterdir()
        entries: list[FileEntry] = []
        truncated = False
        allowed = (path for path in paths if guard.is_allowed(path))
        for path in sorted(allowed, key=lambda item: guard.relative(item)):
            relative = guard.relative(path)
            parts = Path(relative).parts
            if any(part in _ALWAYS_HIDDEN for part in parts):
                continue
            if not arguments.include_hidden and any(part.startswith(".") for part in parts):
                continue
            if len(entries) >= arguments.max_entries:
                truncated = True
                break
            if path.is_symlink():
                continue
            try:
                size = path.stat().st_size if path.is_file() else 0
            except OSError:
                continue
            entries.append(FileEntry(path=relative, is_file=path.is_file(), size_bytes=size))

        return ListFilesResult(
            summary=f"listed {len(entries)} workspace entries",
            entries=tuple(entries),
            truncated=truncated,
            duration_ms=_elapsed_ms(started),
            made_progress=True,
        )

    async def search_code(
        self,
        arguments: DomainModel,
        run: AgentRun,
    ) -> SearchCodeResult:
        started = time.monotonic()
        if not isinstance(arguments, SearchCodeArguments):
            raise TypeError("search_code arguments are invalid")
        handle = self._handles.get(run.workspace_ref.workspace_id)
        guard = WorkspacePathGuard(handle.repo_root, run.spec.allowed_paths)
        base = guard.resolve_directory(arguments.path)
        pattern = guard.validate_glob(arguments.glob)
        query = arguments.query if arguments.case_sensitive else arguments.query.casefold()
        matches: list[CodeMatch] = []
        truncated = False

        allowed = (path for path in base.glob(pattern) if guard.is_allowed(path))
        for path in sorted(allowed, key=lambda item: guard.relative(item)):
            if not path.is_file() or path.is_symlink():
                continue
            relative = guard.relative(path)
            parts = Path(relative).parts
            if any(part in _ALWAYS_HIDDEN for part in parts):
                continue
            if any(part.startswith(".") for part in parts):
                continue
            try:
                if path.stat().st_size > _MAX_SEARCH_FILE_BYTES:
                    continue
                content = path.read_text(encoding="utf-8")
            except OSError, UnicodeDecodeError:
                continue
            if "\x00" in content:
                continue
            for line_number, line in enumerate(content.splitlines(), start=1):
                haystack = line if arguments.case_sensitive else line.casefold()
                if query not in haystack:
                    continue
                if len(matches) >= arguments.max_results:
                    truncated = True
                    break
                matches.append(
                    CodeMatch(
                        path=relative,
                        line=line_number,
                        preview=line[:500],
                    )
                )
            if truncated:
                break

        return SearchCodeResult(
            summary=f"found {len(matches)} code matches",
            matches=tuple(matches),
            truncated=truncated,
            duration_ms=_elapsed_ms(started),
            made_progress=bool(matches),
        )

    async def read_file(
        self,
        arguments: DomainModel,
        run: AgentRun,
    ) -> ReadFileResult:
        started = time.monotonic()
        if not isinstance(arguments, ReadFileArguments):
            raise TypeError("read_file arguments are invalid")
        handle = self._handles.get(run.workspace_ref.workspace_id)
        guard = WorkspacePathGuard(handle.repo_root, run.spec.allowed_paths)
        path = guard.resolve_file(arguments.path)
        if path.stat().st_size > _MAX_READ_FILE_BYTES:
            raise ValueError("file is too large to read")
        try:
            lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
        except UnicodeDecodeError as exc:
            raise ValueError("file is not UTF-8 text") from exc
        end_line = arguments.end_line or min(arguments.start_line + 499, len(lines))
        selected = lines[arguments.start_line - 1 : end_line]
        content = "".join(selected)
        truncated = len(content) > 200_000
        if truncated:
            content = content[:200_000]

        return ReadFileResult(
            summary=f"read {len(selected)} lines from {guard.relative(path)}",
            path=guard.relative(path),
            start_line=arguments.start_line,
            end_line=arguments.start_line + max(len(selected), 1) - 1,
            content=content,
            truncated=truncated,
            duration_ms=_elapsed_ms(started),
            made_progress=True,
        )


def _elapsed_ms(started: float) -> int:
    return max(int((time.monotonic() - started) * 1_000), 0)
