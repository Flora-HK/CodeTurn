import shutil
import subprocess
from pathlib import Path

from codeturn.evaluation.loader import load_task
from codeturn.evaluation.models import EvaluationTask


class PreparedFixture:
    def __init__(
        self,
        *,
        task: EvaluationTask,
        source: Path,
        reference_patch: Path,
    ) -> None:
        self.task = task
        self.source = source
        self.reference_patch = reference_patch


def prepare_fixture(task_dir: Path, destination: Path) -> PreparedFixture:
    task = load_task(task_dir)
    source = destination / "repo"
    shutil.copytree(task_dir / "repo", source)
    _git(source, "init", "-b", "main")
    _git(source, "config", "user.name", "CodeTurn Evaluation")
    _git(source, "config", "user.email", "codeturn@example.invalid")
    _git(source, "add", "-A")
    _git(source, "commit", "-m", "fixture baseline")
    return PreparedFixture(
        task=task,
        source=source,
        reference_patch=task_dir / "reference.patch",
    )


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ("git", "-C", str(repo), *args),
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
