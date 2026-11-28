import json
from pathlib import Path

from repairpilot.evaluation.models import EvaluationTask


def load_task(task_dir: Path) -> EvaluationTask:
    manifest = task_dir / "task.json"
    if not manifest.is_file():
        raise FileNotFoundError(manifest)
    if not (task_dir / "repo").is_dir():
        raise ValueError(f"task {task_dir.name} is missing repo/")
    if not (task_dir / "reference.patch").is_file():
        raise ValueError(f"task {task_dir.name} is missing reference.patch")
    payload = json.loads(manifest.read_text(encoding="utf-8"))
    task = EvaluationTask.model_validate(payload)
    if task.id != task_dir.name:
        raise ValueError(f"task id does not match directory: {task_dir.name}")
    return task


def load_suite(root: Path) -> tuple[EvaluationTask, ...]:
    directories = sorted(path for path in root.iterdir() if path.is_dir())
    if not directories:
        raise ValueError("evaluation suite is empty")
    tasks = tuple(load_task(path) for path in directories)
    ids = [task.id for task in tasks]
    if len(set(ids)) != len(ids):
        raise ValueError("evaluation suite contains duplicate task ids")
    return tasks
