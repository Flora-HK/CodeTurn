import os
from pathlib import Path

from repairpilot.domain.errors import WorkspaceEscape

_SENSITIVE_NAMES = frozenset(
    {
        ".env",
        "credentials",
        "id_dsa",
        "id_ecdsa",
        "id_ed25519",
        "id_rsa",
        "secrets",
    }
)


class WorkspacePathGuard:
    def __init__(self, root: Path, allowed_paths: tuple[str, ...] = ()) -> None:
        try:
            self._root = root.resolve(strict=True)
        except OSError as exc:
            raise WorkspaceEscape("workspace root is unavailable") from exc
        if not self._root.is_dir():
            raise WorkspaceEscape("workspace root is not a directory")
        self._allowed = tuple(
            self._resolve_lexical(value.rstrip("/"), allow_dot=False) for value in allowed_paths
        )

    def resolve_file(self, path: str) -> Path:
        candidate = self._resolve_existing(path, allow_dot=False)
        if not candidate.is_file() or candidate.is_symlink():
            raise WorkspaceEscape("workspace path is not a regular file")
        return candidate

    def resolve_directory(self, path: str) -> Path:
        if path == ".":
            self._ensure_no_symlinks((".",))
            return self._root
        candidate = self._resolve_existing(path, allow_dot=True)
        if not candidate.is_dir() or candidate.is_symlink():
            raise WorkspaceEscape("workspace path is not a directory")
        return candidate

    def resolve_for_write(self, path: str) -> Path:
        parts = self._validate_parts(path, allow_dot=False)
        candidate = self._root.joinpath(*parts)
        self._ensure_allowed(candidate)
        try:
            parent = candidate.parent.resolve(strict=True)
        except OSError as exc:
            raise WorkspaceEscape("workspace parent directory does not exist") from exc
        self._ensure_contained(parent)
        self._ensure_no_symlinks(parts)
        if candidate.exists() and (candidate.is_symlink() or candidate.is_dir()):
            raise WorkspaceEscape("workspace path is not a regular file")
        resolved = candidate.resolve(strict=False)
        self._ensure_contained(resolved)
        self._ensure_allowed(resolved)
        return resolved

    def validate_glob(self, pattern: str) -> str:
        if not pattern or "\x00" in pattern or "\\" in pattern or ":" in pattern:
            raise WorkspaceEscape("glob pattern is invalid")
        if pattern.startswith("/"):
            raise WorkspaceEscape("glob pattern must be relative")
        parts = pattern.split("/")
        if any(not part or part == ".." for part in parts):
            raise WorkspaceEscape("glob pattern is invalid")
        if any(part.startswith(".") and part not in {".", ".."} for part in parts):
            raise WorkspaceEscape("glob pattern targets hidden content")
        return "/".join(parts)

    def relative(self, path: Path) -> str:
        resolved = path.resolve(strict=False)
        self._ensure_contained(resolved)
        return resolved.relative_to(self._root).as_posix()

    def is_allowed(self, path: Path) -> bool:
        try:
            self._ensure_allowed(path.resolve(strict=False))
        except WorkspaceEscape:
            return False
        return True

    def _resolve_existing(self, value: str, *, allow_dot: bool) -> Path:
        parts = self._validate_parts(value, allow_dot=allow_dot)
        self._ensure_no_symlinks(parts)
        candidate = self._root.joinpath(*parts)
        try:
            resolved = candidate.resolve(strict=True)
        except OSError as exc:
            raise WorkspaceEscape("workspace path does not exist") from exc
        self._ensure_contained(resolved)
        self._ensure_allowed(resolved)
        return resolved

    def _resolve_lexical(self, value: str, *, allow_dot: bool) -> Path:
        parts = self._validate_parts(value, allow_dot=allow_dot)
        candidate = self._root.joinpath(*parts).resolve(strict=False)
        self._ensure_contained(candidate)
        return candidate

    def _validate_parts(self, value: str, *, allow_dot: bool) -> tuple[str, ...]:
        if not value or "\x00" in value or "\\" in value or ":" in value:
            raise WorkspaceEscape("workspace path is invalid")
        if value.startswith("/"):
            raise WorkspaceEscape("workspace path must be relative")
        parts = tuple(value.split("/"))
        if any(not part or part == ".." for part in parts):
            raise WorkspaceEscape("workspace path is invalid")
        if any(part.startswith(".") for part in parts if part != "."):
            raise WorkspaceEscape("workspace path targets hidden content")
        if any(part.casefold() in _SENSITIVE_NAMES for part in parts):
            raise WorkspaceEscape("workspace path targets sensitive content")
        if parts == (".",) and not allow_dot:
            raise WorkspaceEscape("workspace path must target a file")
        if len(parts) > 128:
            raise WorkspaceEscape("workspace path is too deep")
        return parts

    def _ensure_no_symlinks(self, parts: tuple[str, ...]) -> None:
        current = self._root
        for part in parts:
            if part == ".":
                continue
            current = current / part
            if current.is_symlink():
                raise WorkspaceEscape("workspace path contains a symbolic link")

    def _ensure_contained(self, path: Path) -> None:
        try:
            path.relative_to(self._root)
        except ValueError as exc:
            raise WorkspaceEscape("workspace path escapes root") from exc

    def _ensure_allowed(self, path: Path) -> None:
        if not self._allowed:
            return
        if not any(
            os.path.normcase(path) == os.path.normcase(allowed) or path.is_relative_to(allowed)
            for allowed in self._allowed
        ):
            raise WorkspaceEscape("workspace path is outside allowed paths")
