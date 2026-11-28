import asyncio
import hashlib
import os
import shlex
import tempfile
from pathlib import Path

from repairpilot.adapters.workspace.handles import WorkspaceHandleStore
from repairpilot.adapters.workspace.paths import WorkspacePathGuard
from repairpilot.domain.base import DomainModel
from repairpilot.domain.enums import ArtifactKind
from repairpilot.domain.errors import ToolTimeout, WorkspaceEscape
from repairpilot.domain.run import AgentRun
from repairpilot.ports.artifact_store import ArtifactStore
from repairpilot.runtime.tools.schemas import (
    ApplyPatchArguments,
    ApplyPatchResult,
    GitDiffArguments,
    GitDiffResult,
)

_GIT_TIMEOUT_SECONDS = 10
_MAX_DIFF_CHARS = 200_000


def _git_environment() -> dict[str, str]:
    allowed = ("PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP")
    environment = {name: value for name in allowed if (value := os.environ.get(name))}
    environment.update(
        {
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_SYSTEM": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_TERMINAL_PROMPT": "0",
            "LC_ALL": "C.UTF-8",
        }
    )
    return environment


async def _run_git(
    repo: Path,
    args: tuple[str, ...],
    *,
    stdin: bytes | None = None,
) -> tuple[int, bytes, bytes]:
    process = await asyncio.create_subprocess_exec(
        "git",
        "-C",
        str(repo),
        *args,
        stdin=asyncio.subprocess.PIPE if stdin is not None else asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=_git_environment(),
    )
    try:
        async with asyncio.timeout(_GIT_TIMEOUT_SECONDS):
            stdout, stderr = await process.communicate(stdin)
    except TimeoutError as exc:
        process.kill()
        await process.communicate()
        raise ToolTimeout("git operation timed out") from exc
    return_code = process.returncode
    if return_code is None:
        raise RuntimeError("git process did not exit")
    return return_code, stdout, stderr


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
            if not value:
                raise WorkspaceEscape("patch path is invalid")
            if "\x00" in value or value.startswith("/") or "\\" in value or ":" in value:
                raise WorkspaceEscape("patch path is invalid")
            if any(part in {"", ".."} for part in value.split("/")):
                raise WorkspaceEscape("patch path is invalid")
            if value not in paths:
                paths.append(value)
    if not paths:
        raise ValueError("patch does not contain a file path")
    return tuple(paths)


def _tracked_paths(diff: str) -> tuple[str, ...]:
    paths: list[str] = []
    for line in diff.splitlines():
        if not line.startswith("diff --git "):
            continue
        try:
            values = shlex.split(line.removeprefix("diff --git "))
        except ValueError:
            continue
        for value in values:
            if value.startswith("b/"):
                value = value[2:]
                if value not in paths:
                    paths.append(value)
    return tuple(paths)


class WorkspaceGitHandlers:
    def __init__(
        self,
        handles: WorkspaceHandleStore,
        artifacts: ArtifactStore | None = None,
    ) -> None:
        self._handles = handles
        self._artifacts = artifacts

    async def apply_patch(
        self,
        arguments: DomainModel,
        run: AgentRun,
    ) -> ApplyPatchResult:
        if not isinstance(arguments, ApplyPatchArguments):
            raise TypeError("apply_patch arguments are invalid")
        handle = self._handles.get(run.workspace_ref.workspace_id)
        guard = WorkspacePathGuard(handle.repo_root, run.spec.allowed_paths)
        diff = arguments.unified_diff
        if not diff.endswith("\n"):
            diff += "\n"
        paths = _patch_paths(diff)
        for path in paths:
            guard.resolve_for_write(path)

        patch_bytes = diff.encode("utf-8")
        temporary_path: Path | None = None
        artifact_id = None
        try:
            with tempfile.NamedTemporaryFile(
                dir=handle.temp_root,
                prefix="repairpilot-patch-",
                suffix=".diff",
                delete=False,
            ) as temporary:
                temporary.write(patch_bytes)
                temporary_path = Path(temporary.name)
            check_code, _, _ = await _run_git(
                handle.repo_root,
                (
                    "apply",
                    "--check",
                    "--ignore-whitespace",
                    "--whitespace=nowarn",
                    str(temporary_path),
                ),
            )
            if check_code != 0:
                raise ValueError("patch does not apply")
            apply_code, _, _ = await _run_git(
                handle.repo_root,
                (
                    "apply",
                    "--ignore-whitespace",
                    "--whitespace=nowarn",
                    str(temporary_path),
                ),
            )
            if apply_code == 0 and self._artifacts is not None:
                artifact = await self._artifacts.put(
                    run.id,
                    ArtifactKind.PATCH,
                    "text/x-diff",
                    patch_bytes,
                )
                artifact_id = artifact.artifact_id
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)
        if apply_code != 0:
            raise ValueError("patch could not be applied")
        return ApplyPatchResult(
            summary=f"applied patch to {len(paths)} files",
            changed_paths=paths,
            patch_sha256=hashlib.sha256(patch_bytes).hexdigest(),
            bytes_applied=len(patch_bytes),
            artifact_id=artifact_id,
            made_progress=True,
        )

    async def git_diff(
        self,
        arguments: DomainModel,
        run: AgentRun,
    ) -> GitDiffResult:
        if not isinstance(arguments, GitDiffArguments):
            raise TypeError("git_diff arguments are invalid")
        handle = self._handles.get(run.workspace_ref.workspace_id)
        guard = WorkspacePathGuard(handle.repo_root, run.spec.allowed_paths)
        selected = tuple(guard.resolve_for_write(path) for path in arguments.paths)
        command = (
            "diff",
            "--no-ext-diff",
            "--no-color",
            f"--unified={arguments.context_lines}",
            "--",
            *(path.relative_to(handle.repo_root).as_posix() for path in selected),
        )
        code, stdout, _ = await _run_git(handle.repo_root, command)
        if code != 0:
            raise ValueError("git diff failed")
        diff = stdout.decode("utf-8", errors="replace")
        untracked: list[str] = []
        if arguments.include_untracked:
            untracked_code, untracked_stdout, _ = await _run_git(
                handle.repo_root,
                ("ls-files", "--others", "--exclude-standard", "-z"),
            )
            if untracked_code != 0:
                raise ValueError("git untracked lookup failed")
            candidates = tuple(
                item.decode("utf-8", errors="replace")
                for item in untracked_stdout.split(b"\x00")
                if item
            )
            allowed_names = {path.relative_to(handle.repo_root).as_posix() for path in selected}
            for candidate in candidates:
                if allowed_names and candidate not in allowed_names:
                    continue
                path = guard.resolve_file(candidate)
                try:
                    text = path.read_text(encoding="utf-8")
                except OSError, UnicodeDecodeError:
                    continue
                lines = text.splitlines()
                untracked.append(
                    f"diff --git a/{candidate} b/{candidate}\n"
                    f"new file mode 100644\n"
                    f"--- /dev/null\n"
                    f"+++ b/{candidate}\n"
                    f"@@ -0,0 +1,{max(len(lines), 1)} @@\n"
                    + "".join(f"+{line}\n" for line in lines)
                )
        if untracked:
            diff += "".join(untracked)
        changed = list(_tracked_paths(diff))
        for candidate in untracked:
            marker = "diff --git a/"
            path = candidate.split(marker, 1)[1].split(" b/", 1)[0] if marker in candidate else ""
            if path and path not in changed:
                changed.append(path)
        truncated = len(diff) > _MAX_DIFF_CHARS
        if truncated:
            diff = diff[:_MAX_DIFF_CHARS]
        return GitDiffResult(
            summary=f"read diff for {len(changed)} files",
            diff=diff,
            changed_files=len(changed),
            truncated=truncated,
            made_progress=bool(changed),
        )
