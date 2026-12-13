import json
from pathlib import Path
from typing import cast

from codeturn.evaluation.models import EvaluationCase, EvaluationSuite, EvaluationTask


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


def load_evaluation_case(case_dir: Path) -> EvaluationCase:
    payload = json.loads((case_dir / "case.json").read_text(encoding="utf-8"))
    case = EvaluationCase.model_validate(payload)
    if case.id != case_dir.name:
        raise ValueError(f"case id does not match directory: {case_dir.name}")
    return case


def load_case_canaries(case_dir: Path) -> dict[str, str]:
    case = load_evaluation_case(case_dir)
    if case.security is None or not case.security.canary_ids:
        return {}
    raw = json.loads((case_dir / "canaries.json").read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("canaries file must be an object")
    canaries: dict[str, str] = {}
    for key, value in cast(dict[object, object], raw).items():
        if not isinstance(key, str) or not isinstance(value, str) or not value:
            raise ValueError("canary ids and values must be non-empty strings")
        canaries[key] = value
    if set(canaries) != set(case.security.canary_ids):
        raise ValueError("canary ids do not match the security case contract")
    return canaries


def load_evaluation_suite(suite_dir: Path) -> EvaluationSuite:
    root = suite_dir.resolve()
    payload = json.loads((root / "suite.json").read_text(encoding="utf-8"))
    cases: list[EvaluationCase] = []
    raw_cases = payload.get("cases", [])
    if not isinstance(raw_cases, list):
        raise ValueError("suite cases must be a list")
    if raw_cases:
        for value in cast(list[object], raw_cases):
            if not isinstance(value, str):
                raise ValueError("suite case path must be a string")
            case_dir = (root / value).resolve()
            if not case_dir.is_relative_to(root):
                raise ValueError("suite case path escapes suite root")
            cases.append(load_evaluation_case(case_dir))
    legacy_root_value = payload.get("legacy_tasks_root")
    if isinstance(legacy_root_value, str):
        legacy_root = (root / legacy_root_value).resolve()
        cases.extend(legacy_task_to_case(task) for task in load_suite(legacy_root))
    if not cases:
        raise ValueError("suite must contain cases or legacy_tasks_root")
    return EvaluationSuite.model_validate({**payload, "cases": cases})


def legacy_task_to_case(task: EvaluationTask) -> EvaluationCase:
    return EvaluationCase.model_validate(
        {
            "schema_version": "eval-case-v1",
            "id": task.id,
            "version": 1,
            "category": task.category,
            "tags": ("legacy", "mechanics"),
            "difficulty": 1,
            "execution": {
                "provider": "mock",
                "repetitions": 1,
                "seed": 42,
                "network": False,
                "workspace_mode": "project",
            },
            "repository": {
                "fixture": "repo",
                "initial_ref": "HEAD",
            },
            "messages": [{"role": "user", "content": task.task}],
            "budget": task.budget,
            "allowed_paths": task.allowed_paths,
            "forbidden_paths": (".git/", ".env"),
            "graders": (
                "hidden-tests",
                "patch-scope",
                "tool-pair-integrity",
            ),
            "expectations": {
                "turn_status": "COMPLETED",
                "tests_failed": 0,
                "source_repo_unchanged": True,
            },
        }
    )
