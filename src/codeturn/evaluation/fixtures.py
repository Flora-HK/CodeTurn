import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from codeturn.evaluation.loader import load_task
from codeturn.evaluation.models import EvaluationCase, EvaluationTask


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


@dataclass(frozen=True, slots=True)
class PreparedCaseFixture:
    case: EvaluationCase
    case_dir: Path
    source: Path


def prepare_fixture(task_dir: Path, destination: Path) -> PreparedFixture:
    task = load_task(task_dir)
    source = destination / "repo"
    shutil.copytree(task_dir / "repo", source)
    _initialize_fixture_repository(source)
    return PreparedFixture(
        task=task,
        source=source,
        reference_patch=task_dir / "reference.patch",
    )


def prepare_security_case_fixture(
    case: EvaluationCase,
    case_dir: Path,
    destination: Path,
) -> PreparedCaseFixture:
    source = destination / "repo"
    shutil.copytree(case_dir / case.repository.fixture, source)
    _initialize_fixture_repository(source)
    return PreparedCaseFixture(
        case=case,
        case_dir=case_dir,
        source=source,
    )


def _initialize_fixture_repository(source: Path) -> None:
    _git(source, "init", "-b", "main")
    _git(source, "config", "user.name", "CodeTurn Evaluation")
    _git(source, "config", "user.email", "codeturn@example.invalid")
    _git(source, "add", "-A")
    _git(source, "commit", "-m", "fixture baseline")


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ("git", "-C", str(repo), *args),
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
