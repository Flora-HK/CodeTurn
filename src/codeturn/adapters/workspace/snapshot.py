import os
import subprocess
from pathlib import Path

from codeturn.adapters.workspace.handles import WorkspaceUnavailable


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


def run_git(*args: str, cwd: Path | None = None) -> str:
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
        raise WorkspaceUnavailable("workspace git operation failed") from exc
    return result.stdout.strip()


def clone_snapshot(source: Path, destination: Path, base_commit: str | None) -> str:
    requested = base_commit or "HEAD"
    commit = run_git("rev-parse", "--verify", f"{requested}^{{commit}}", cwd=source)
    destination.parent.mkdir(parents=True, exist_ok=True)
    run_git("clone", "--no-hardlinks", "--no-checkout", str(source), str(destination))
    run_git("checkout", "--detach", commit, cwd=destination)
    if run_git("remote", cwd=destination):
        run_git("remote", "remove", "origin", cwd=destination)
    return commit


def initialize_empty_snapshot(destination: Path) -> str:
    destination.mkdir(parents=True, exist_ok=True)
    run_git("init", "-b", "main", cwd=destination)
    run_git(
        "-c",
        "user.name=CodeTurn",
        "-c",
        "user.email=codeturn@example.invalid",
        "commit",
        "--allow-empty",
        "--no-gpg-sign",
        "-m",
        "Initialize CodeTurn workspace",
        cwd=destination,
    )
    return snapshot_commit(destination)


def snapshot_commit(repo: Path) -> str:
    return run_git("rev-parse", "HEAD", cwd=repo)


def commit_is_ancestor(repo: Path, ancestor: str, descendant: str) -> bool:
    try:
        resolved = run_git(
            "rev-parse",
            "--verify",
            f"{ancestor}^{{commit}}",
            cwd=repo,
        )
        merge_base = run_git("merge-base", resolved, descendant, cwd=repo)
    except WorkspaceUnavailable:
        return False
    return merge_base == resolved


def commit_workspace(repo: Path) -> str:
    status = run_git("status", "--porcelain", cwd=repo)
    if not status:
        return snapshot_commit(repo)
    run_git("add", "-A", cwd=repo)
    run_git(
        "-c",
        "user.name=CodeTurn Runtime",
        "-c",
        "user.email=codeturn@localhost.invalid",
        "commit",
        "--no-gpg-sign",
        "-m",
        "CodeTurn turn checkpoint",
        cwd=repo,
    )
    return snapshot_commit(repo)
