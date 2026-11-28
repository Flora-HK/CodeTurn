import os
import subprocess
from pathlib import Path

from repairpilot.domain.errors import WorkspaceUnavailable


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


def _run_git(*args: str, cwd: Path | None = None) -> str:
    command = ("git", *(("-C", str(cwd)) if cwd is not None else ()), *args)
    try:
        result = subprocess.run(
            command,
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=_git_environment(),
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise WorkspaceUnavailable("workspace snapshot could not be created") from exc
    return result.stdout.strip()


def clone_snapshot(source: Path, destination: Path, base_commit: str | None) -> str:
    requested = base_commit or "HEAD"
    commit = _run_git("rev-parse", "--verify", f"{requested}^{{commit}}", cwd=source)
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        _run_git(
            "clone",
            "--no-hardlinks",
            "--no-checkout",
            str(source),
            str(destination),
        )
        _run_git("checkout", "--detach", commit, cwd=destination)
        if _run_git("remote", cwd=destination):
            _run_git("remote", "remove", "origin", cwd=destination)
    except WorkspaceUnavailable:
        raise
    return commit


def snapshot_commit(repo: Path) -> str:
    return _run_git("rev-parse", "HEAD", cwd=repo)
