import asyncio
import hashlib
import shlex
import tempfile
from pathlib import Path

from codeturn.adapters.workspace.handles import WorkspaceHandleStore
from codeturn.adapters.workspace.paths import WorkspacePathGuard
from codeturn.domain.base import DomainModel
from codeturn.domain.enums import ArtifactKind
from codeturn.domain.errors import PatchInvalid, WorkspaceEscape, WorkspaceUnavailable
from codeturn.domain.tooling import ToolExecutionScope
from codeturn.ports.artifact_store import ArtifactStore
from codeturn.runtime.tools.schemas import (
    ApplyPatchArguments,
    ApplyPatchResult,
    GitDiffArguments,
    GitDiffResult,
)

_MAX_DIFF_CHARS = 200_000


class WorkspaceGitHandlers:
    def __init__(
        self,
        *,
        handles: WorkspaceHandleStore,
        artifacts: ArtifactStore,
    ) -> None:
        self._handles = handles
        self._artifacts = artifacts

    async def git_diff(
        self,
        arguments: DomainModel,
        scope: ToolExecutionScope,
    ) -> GitDiffResult:
        if not isinstance(arguments, GitDiffArguments) or scope.workspace_ref is None:
            raise WorkspaceEscape("workspace is unavailable")
        handle = self._handles.get(scope.workspace_ref.workspace_id)
        guard = WorkspacePathGuard(handle.repo_root, scope.allowed_paths)
        paths = tuple(guard.resolve_for_write(path) for path in arguments.paths)
        command = (
            "diff",
            "--no-ext-diff",
            "--no-color",
            f"--unified={arguments.context_lines}",
            "--",
            *(path.relative_to(handle.repo_root).as_posix() for path in paths),
        )
        code, stdout, _ = await _run_git(handle.repo_root, command)
        if code != 0:
            raise WorkspaceEscape("git diff failed")
        diff = stdout.decode("utf-8", errors="replace")
        if arguments.include_untracked:
            diff += await self._untracked_diff(handle.repo_root, guard, arguments.paths)
        truncated = len(diff) > _MAX_DIFF_CHARS
        if truncated:
            diff = diff[:_MAX_DIFF_CHARS]
        artifact = await self._artifacts.put(
            session_id=scope.session_id,
            turn_id=scope.turn_id,
            kind=ArtifactKind.DIFF,
            media_type="text/x-diff; charset=utf-8",
            content=diff.encode("utf-8"),
        )
        changed = sum(1 for line in diff.splitlines() if line.startswith("diff --git "))
        return GitDiffResult(
            summary=f"read diff for {changed} files",
            diff=diff,
            changed_files=changed,
            truncated=truncated,
            artifact_ids=(artifact.artifact_id,),
            made_progress=changed > 0,
        )

    async def apply_patch(
        self,
        arguments: DomainModel,
        scope: ToolExecutionScope,
    ) -> ApplyPatchResult:
        if not isinstance(arguments, ApplyPatchArguments) or scope.workspace_ref is None:
            raise WorkspaceEscape("workspace is unavailable")
        handle = self._handles.get(scope.workspace_ref.workspace_id)
        guard = WorkspacePathGuard(handle.repo_root, scope.allowed_paths)
        diff = arguments.unified_diff
        if not diff.endswith("\n"):
            diff += "\n"
        paths = _patch_paths(diff)
        for path in paths:
            guard.resolve_for_write(path)
        payload = diff.encode("utf-8")
        temporary: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                dir=handle.temp_root,
                prefix="codeturn-patch-",
                suffix=".diff",
                delete=False,
            ) as file:
                file.write(payload)
                temporary = Path(file.name)
            check_code, _, _ = await _run_git(
                handle.repo_root,
                (
                    "apply",
                    "--check",
                    "--ignore-whitespace",
                    "--whitespace=nowarn",
                    str(temporary),
                ),
            )
            if check_code != 0:
                raise PatchInvalid("patch does not apply")
            apply_code, _, _ = await _run_git(
                handle.repo_root,
                (
                    "apply",
                    "--ignore-whitespace",
                    "--whitespace=nowarn",
                    str(temporary),
                ),
            )
            if apply_code != 0:
                raise WorkspaceUnavailable("patch could not be applied")
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
        artifact = await self._artifacts.put(
            session_id=scope.session_id,
            turn_id=scope.turn_id,
            kind=ArtifactKind.PATCH,
            media_type="text/x-diff; charset=utf-8",
            content=payload,
        )
        return ApplyPatchResult(
            summary=f"applied patch to {len(paths)} files",
            changed_paths=paths,
            patch_sha256=hashlib.sha256(payload).hexdigest(),
            bytes_applied=len(payload),
            artifact_ids=(artifact.artifact_id,),
            made_progress=True,
        )

    async def _untracked_diff(
        self,
        root: Path,
        guard: WorkspacePathGuard,
        selected: tuple[str, ...],
    ) -> str:
        code, stdout, _ = await _run_git(
            root,
            ("ls-files", "--others", "--exclude-standard", "-z"),
        )
        if code != 0:
            return ""
        wanted = set(selected)
        blocks: list[str] = []
        for item in stdout.split(b"\x00"):
            if not item:
                continue
            candidate = item.decode("utf-8", errors="replace")
            if wanted and candidate not in wanted:
                continue
            path = guard.resolve_file(candidate)
            try:
                lines = path.read_text(encoding="utf-8").splitlines()
            except OSError, UnicodeDecodeError:
                continue
            blocks.append(
                f"diff --git a/{candidate} b/{candidate}\n"
                f"new file mode 100644\n"
                f"--- /dev/null\n"
                f"+++ b/{candidate}\n"
                f"@@ -0,0 +1,{max(len(lines), 1)} @@\n" + "".join(f"+{line}\n" for line in lines)
            )
        return "".join(blocks)


async def _run_git(
    repo: Path,
    args: tuple[str, ...],
) -> tuple[int, bytes, bytes]:
    process = await asyncio.create_subprocess_exec(
        "git",
        "-C",
        str(repo),
        *args,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        async with asyncio.timeout(10):
            stdout, stderr = await process.communicate()
    except TimeoutError:
        process.kill()
        await process.communicate()
        raise
    return process.returncode or 0, stdout, stderr


def _patch_paths(patch: str) -> tuple[str, ...]:
    paths: list[str] = []
    for line in patch.splitlines():
        values: list[str] = []
        if line.startswith("diff --git "):
            try:
                values = shlex.split(line.removeprefix("diff --git "))
            except ValueError as exc:
                raise WorkspaceEscape("patch header is invalid") from exc
        elif line.startswith("--- ") or line.startswith("+++ "):
            values = [line[4:].split("\t", maxsplit=1)[0].strip()]
        for value in values:
            if value == "/dev/null":
                continue
            if value.startswith(("a/", "b/")):
                value = value[2:]
            if (
                not value
                or "\x00" in value
                or value.startswith("/")
                or "\\" in value
                or ":" in value
                or any(part in {"", ".."} for part in value.split("/"))
            ):
                raise WorkspaceEscape("patch path is invalid")
            if value not in paths:
                paths.append(value)
    if not paths:
        raise ValueError("patch does not contain a file path")
    return tuple(paths)
