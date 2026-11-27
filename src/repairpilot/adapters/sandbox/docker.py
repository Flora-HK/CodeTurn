import asyncio
import os
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import cast
from uuid import UUID, uuid4

from repairpilot.adapters.artifacts.local import LocalArtifactWriter
from repairpilot.adapters.workspace.handles import WorkspaceHandleStore
from repairpilot.domain.enums import ArtifactKind, WorkspaceState
from repairpilot.domain.errors import SandboxUnavailable, ToolTimeout
from repairpilot.domain.tooling import CommandResult
from repairpilot.domain.workspace import WorkspaceRef


@dataclass(frozen=True, slots=True)
class ProcessResult:
    return_code: int
    stdout: bytes
    stderr: bytes
    truncated: bool
    timed_out: bool


ProcessRunner = Callable[[tuple[str, ...], float, int], Awaitable[ProcessResult]]


def container_user(uid: int | None, gid: int | None) -> str:
    if uid is None or gid is None or uid == 0:
        return "10001:10001"
    return f"{uid}:{gid}"


@dataclass(frozen=True, slots=True)
class SandboxLimits:
    cpu: float
    memory_bytes: int
    pids: int
    max_file_bytes: int
    max_open_files: int


class DockerSandboxProvider:
    def __init__(
        self,
        *,
        handles: WorkspaceHandleStore,
        artifacts: LocalArtifactWriter,
        image: str,
        limits: SandboxLimits,
        process_runner: ProcessRunner | None = None,
    ) -> None:
        self._handles = handles
        self._artifacts = artifacts
        self._image = image
        self._limits = limits
        self._process_runner = process_runner or _run_process

    async def execute(
        self,
        workspace: WorkspaceRef,
        run_id: UUID,
        command: tuple[str, ...],
        *,
        timeout_seconds: int,
        max_output_bytes: int,
    ) -> CommandResult:
        if workspace.state is not WorkspaceState.READY:
            raise SandboxUnavailable("workspace is not ready")
        if not command:
            raise SandboxUnavailable("sandbox command is empty")
        handle = self._handles.get(workspace.workspace_id)
        container_name = f"repairpilot-{workspace.workspace_id.hex[:8]}-{uuid4().hex[:12]}"
        arguments = self._docker_arguments(
            repo_root=handle.repo_root,
            container_name=container_name,
            command=command,
            user=_current_user(),
        )
        timeout = max(min(timeout_seconds, 600), 1)
        output_limit = max(max_output_bytes, 1)
        started = time.monotonic()
        try:
            process = await self._process_runner(arguments, timeout, output_limit)
        except OSError as exc:
            raise SandboxUnavailable("docker is unavailable") from exc
        duration_ms = max(int((time.monotonic() - started) * 1_000), 0)

        stdout_artifact = self._artifacts.write(
            workspace.workspace_id,
            run_id,
            ArtifactKind.TEST_LOG,
            "text/plain; charset=utf-8",
            process.stdout,
        )
        stderr_artifact = self._artifacts.write(
            workspace.workspace_id,
            run_id,
            ArtifactKind.TEST_LOG,
            "text/plain; charset=utf-8",
            process.stderr,
        )
        if process.timed_out:
            await self._remove_container(container_name)
            raise ToolTimeout("sandbox command timed out")
        if process.return_code == 125:
            raise SandboxUnavailable("docker could not start the sandbox command")
        stdout_summary, stdout_truncated = _summary(process.stdout)
        stderr_summary, stderr_truncated = _summary(process.stderr)
        return CommandResult(
            exit_code=process.return_code,
            timed_out=False,
            duration_ms=duration_ms,
            stdout_summary=stdout_summary,
            stderr_summary=stderr_summary,
            truncated=(
                process.truncated
                or stdout_artifact.truncated
                or stderr_artifact.truncated
                or stdout_truncated
                or stderr_truncated
            ),
            stdout_artifact_id=stdout_artifact.ref.artifact_id,
            stderr_artifact_id=stderr_artifact.ref.artifact_id,
        )

    def _docker_arguments(
        self,
        *,
        repo_root: Path,
        container_name: str,
        command: tuple[str, ...],
        user: str,
    ) -> tuple[str, ...]:
        memory = f"{self._limits.memory_bytes // (1024 * 1024)}m"
        file_limit = str(self._limits.max_file_bytes)
        open_files = str(self._limits.max_open_files)
        return (
            "docker",
            "run",
            "--rm",
            "--name",
            container_name,
            "--network",
            "none",
            "--user",
            user,
            "--read-only",
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,size=67108864",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--pids-limit",
            str(self._limits.pids),
            "--memory",
            memory,
            "--cpus",
            str(self._limits.cpu),
            "--ulimit",
            f"fsize={file_limit}:{file_limit}",
            "--ulimit",
            f"nofile={open_files}:{open_files}",
            "--mount",
            f"type=bind,source={repo_root.resolve()},target=/workspace",
            "--workdir",
            "/workspace",
            self._image,
            *command,
        )

    async def _remove_container(self, container_name: str) -> None:
        try:
            await self._process_runner(
                ("docker", "rm", "-f", container_name),
                10,
                16_384,
            )
        except OSError:
            return


async def _run_process(
    command: tuple[str, ...],
    timeout_seconds: float,
    max_output_bytes: int,
) -> ProcessResult:
    try:
        process = await asyncio.create_subprocess_exec(
            *command,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except OSError as exc:
        raise SandboxUnavailable("docker is unavailable") from exc

    if process.stdout is None or process.stderr is None:
        raise SandboxUnavailable("docker output pipes are unavailable")
    stdout_task = asyncio.create_task(_read_bounded(process.stdout, max_output_bytes))
    stderr_task = asyncio.create_task(_read_bounded(process.stderr, max_output_bytes))
    timed_out = False
    try:
        async with asyncio.timeout(timeout_seconds):
            await process.wait()
    except TimeoutError:
        timed_out = True
        process.kill()
        await process.wait()

    stdout, stdout_truncated = await stdout_task
    stderr, stderr_truncated = await stderr_task
    return_code = process.returncode
    if return_code is None:
        raise SandboxUnavailable("docker process did not exit")
    return ProcessResult(
        return_code=return_code,
        stdout=stdout,
        stderr=stderr,
        truncated=stdout_truncated or stderr_truncated,
        timed_out=timed_out,
    )


async def _read_bounded(
    stream: asyncio.StreamReader,
    limit: int,
) -> tuple[bytes, bool]:
    chunks: list[bytes] = []
    total = 0
    truncated = False
    while chunk := await stream.read(65_536):
        remaining = limit - total
        if remaining > 0:
            kept = chunk[:remaining]
            chunks.append(kept)
            total += len(kept)
        if len(chunk) > remaining:
            truncated = True
    return b"".join(chunks), truncated


def _summary(content: bytes) -> tuple[str, bool]:
    text = content.decode("utf-8", errors="replace")
    if len(text) <= 8_000:
        return text, False
    return text[-8_000:], True


def _current_user() -> str:
    uid_factory = cast(Callable[[], int] | None, getattr(os, "getuid", None))
    gid_factory = cast(Callable[[], int] | None, getattr(os, "getgid", None))
    uid = uid_factory() if uid_factory is not None else None
    gid = gid_factory() if gid_factory is not None else None
    return container_user(uid, gid)
