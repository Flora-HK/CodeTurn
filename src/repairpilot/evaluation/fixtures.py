import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from repairpilot.evaluation.loader import load_task
from repairpilot.evaluation.models import EvaluationTask


@dataclass(frozen=True, slots=True)
class PreparedFixture:
    task: EvaluationTask
    source: Path
    base_commit: str
    reference_patch: Path


def prepare_fixture(task_dir: Path, destination: Path) -> PreparedFixture:
    task = load_task(task_dir)
    repo_source = task_dir / "repo"
    if any(path.is_symlink() for path in repo_source.rglob("*")):
        raise ValueError("fixture repository cannot contain symlinks")
    if destination.exists() and any(destination.iterdir()):
        raise ValueError("fixture destination must be empty")
    destination.mkdir(parents=True, exist_ok=True)
    source = destination / "repo"
    shutil.copytree(repo_source, source)
    _git(source, "init", "-b", "main")
    _git(source, "config", "user.name", "RepairPilot Evaluation")
    _git(source, "config", "user.email", "repairpilot@example.invalid")
    _git(source, "add", "-A")
    _git(source, "commit", "-m", "fixture baseline")
    return PreparedFixture(
        task=task,
        source=source,
        base_commit=_git(source, "rev-parse", "HEAD"),
        reference_patch=task_dir / "reference.patch",
    )


def _git(repo: Path, *args: str) -> str:
    completed = subprocess.run(
        ("git", "-C", str(repo), *args),
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return completed.stdout.strip()
