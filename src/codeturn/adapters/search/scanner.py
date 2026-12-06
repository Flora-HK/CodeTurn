import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path

from codeturn.adapters.workspace.handles import WorkspaceHandleStore
from codeturn.adapters.workspace.paths import WorkspacePathGuard
from codeturn.domain.enums import WorkspaceState
from codeturn.domain.errors import WorkspaceUnavailable
from codeturn.domain.extensions import RepositoryFileInfo, RepositoryScanResult
from codeturn.domain.workspace import WorkspaceRef

_EXCLUDED_DIRECTORIES = frozenset(
    {
        "__pycache__",
        "artifacts",
        "build",
        "coverage",
        "dist",
        "generated",
        "node_modules",
        "target",
        "vendor",
        "vendors",
    }
)
_BINARY_EXTENSIONS = frozenset(
    {
        ".7z",
        ".avi",
        ".bin",
        ".bmp",
        ".class",
        ".dll",
        ".docx",
        ".exe",
        ".gif",
        ".gz",
        ".ico",
        ".jar",
        ".jpeg",
        ".jpg",
        ".mkv",
        ".mov",
        ".mp3",
        ".mp4",
        ".pdf",
        ".png",
        ".pyc",
        ".so",
        ".tar",
        ".webp",
        ".wav",
        ".woff",
        ".woff2",
        ".xlsx",
        ".zip",
    }
)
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
_SENSITIVE_SUFFIXES = frozenset({".key", ".p12", ".pem", ".pfx"})
_LANGUAGES = {
    ".c": "c",
    ".cc": "cpp",
    ".cpp": "cpp",
    ".css": "css",
    ".go": "go",
    ".h": "c",
    ".hpp": "cpp",
    ".html": "html",
    ".java": "java",
    ".js": "javascript",
    ".json": "json",
    ".jsx": "javascript",
    ".md": "markdown",
    ".mdx": "markdown",
    ".py": "python",
    ".pyi": "python",
    ".rs": "rust",
    ".sql": "sql",
    ".toml": "toml",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".yaml": "yaml",
    ".yml": "yaml",
}


@dataclass(frozen=True, slots=True)
class RepositoryScanConfig:
    max_files: int = 20_000
    max_file_bytes: int = 1_048_576
    excluded_directories: tuple[str, ...] = ()


class RepositoryScanner:
    def __init__(
        self,
        handles: WorkspaceHandleStore,
        *,
        config: RepositoryScanConfig | None = None,
    ) -> None:
        self._handles = handles
        self._config = config or RepositoryScanConfig()

    def scan(self, workspace: WorkspaceRef) -> RepositoryScanResult:
        if workspace.state is not WorkspaceState.READY:
            raise WorkspaceUnavailable("workspace is not ready")
        handle = self._handles.get(workspace.workspace_id)
        guard = WorkspacePathGuard(handle.repo_root)
        excluded: dict[str, int] = {}
        files: list[RepositoryFileInfo] = []
        truncated = False

        stop = False
        for current, directories, names in os.walk(
            handle.repo_root,
            topdown=True,
            followlinks=False,
        ):
            current_path = Path(current)
            kept_directories: list[str] = []
            for directory in sorted(directories):
                candidate = current_path / directory
                reasons = _directory_exclusions(
                    directory,
                    candidate,
                    additional=self._config.excluded_directories,
                )
                if reasons:
                    _increment(excluded, reasons)
                    continue
                kept_directories.append(directory)
            directories[:] = kept_directories

            for name in sorted(names):
                candidate = current_path / name
                try:
                    relative = guard.relative(candidate)
                except Exception:
                    _increment(excluded, ("unsafe",))
                    continue
                reasons = _file_exclusions(candidate, relative)
                if reasons:
                    _increment(excluded, reasons)
                    continue
                try:
                    size = candidate.stat().st_size
                except OSError:
                    _increment(excluded, ("unreadable",))
                    continue
                if size > self._config.max_file_bytes:
                    _increment(excluded, ("too_large",))
                    continue
                try:
                    content = candidate.read_bytes()
                except OSError:
                    _increment(excluded, ("unreadable",))
                    continue
                if b"\x00" in content[:8192]:
                    _increment(excluded, ("binary",))
                    continue
                files.append(
                    RepositoryFileInfo(
                        path=relative,
                        language=language_for_path(relative),
                        size_bytes=len(content),
                        sha256=hashlib.sha256(content).hexdigest(),
                        is_test=_is_test_path(relative),
                    )
                )
                if len(files) >= self._config.max_files:
                    truncated = True
                    stop = True
                    break
            if stop:
                break

        return RepositoryScanResult(
            files=tuple(files),
            manifest_sha256=_manifest_sha(files),
            excluded_by_reason=dict(sorted(excluded.items())),
            truncated=truncated,
        )


def language_for_path(path: str) -> str:
    return _LANGUAGES.get(Path(path).suffix.casefold(), "text")


def _manifest_sha(files: list[RepositoryFileInfo]) -> str:
    payload = [
        {
            "path": item.path,
            "language": item.language,
            "size_bytes": item.size_bytes,
            "sha256": item.sha256,
            "is_test": item.is_test,
        }
        for item in files
    ]
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _directory_exclusions(
    name: str,
    path: Path,
    *,
    additional: tuple[str, ...] = (),
) -> tuple[str, ...]:
    reasons: list[str] = []
    if path.is_symlink() or path.is_junction():
        reasons.append("symlink")
    folded = name.casefold()
    if folded.startswith("."):
        reasons.append("hidden")
    if folded in _EXCLUDED_DIRECTORIES or folded in {
        value.casefold() for value in additional
    }:
        reasons.append("directory")
    if _sensitive_name(name):
        reasons.append("sensitive")
    return tuple(reasons)


def _file_exclusions(path: Path, relative: str) -> tuple[str, ...]:
    reasons: list[str] = []
    if path.is_symlink():
        reasons.append("symlink")
    if any(part.startswith(".") for part in Path(relative).parts):
        reasons.append("hidden")
    if _sensitive_name(path.name):
        reasons.append("sensitive")
    if path.suffix.casefold() in _BINARY_EXTENSIONS:
        reasons.append("binary")
    return tuple(reasons)


def _sensitive_name(name: str) -> bool:
    folded = name.casefold()
    return (
        folded in _SENSITIVE_NAMES
        or folded.startswith((".env.", "secret", "credential"))
        or any(folded.endswith(suffix) for suffix in _SENSITIVE_SUFFIXES)
    )


def _is_test_path(path: str) -> bool:
    parts = tuple(part.casefold() for part in Path(path).parts)
    name = parts[-1]
    return (
        "test" in parts
        or "tests" in parts
        or name.startswith("test_")
        or name.endswith(("_test.py", "_test.ts", "_test.tsx", "_test.js", "_test.jsx"))
        or ".test." in name
        or ".spec." in name
    )


def _increment(counts: dict[str, int], reasons: tuple[str, ...]) -> None:
    for reason in reasons:
        counts[reason] = counts.get(reason, 0) + 1
