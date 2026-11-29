import json
from pathlib import Path

from codeturn.evaluation.models import EvaluationTask


def load_task(task_dir: Path) -> EvaluationTask:
    payload = json.loads((task_dir / "task.json").read_text(encoding="utf-8"))
    task = EvaluationTask.model_validate(payload)
    if task.id != task_dir.name:
        raise ValueError(f"task id does not match directory: {task_dir.name}")
    return task


def load_suite(root: Path) -> tuple[EvaluationTask, ...]:
    tasks = tuple(load_task(path) for path in sorted(root.iterdir()) if path.is_dir())
    if len(tasks) != 20:
        raise ValueError(f"expected 20 evaluation tasks, found {len(tasks)}")
    return tasks
