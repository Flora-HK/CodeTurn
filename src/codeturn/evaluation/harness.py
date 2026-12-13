from pathlib import Path

from codeturn.evaluation.loader import load_evaluation_suite, load_suite
from codeturn.evaluation.report import write_suite_report
from codeturn.evaluation.runner import EvaluationRunner


async def run_evaluation_suite(
    *,
    suite_dir: Path,
    output_root: Path,
    run_id: str,
    agent_git_sha: str,
    case_ids: tuple[str, ...] | None = None,
    baselines: tuple[str, ...] = ("b2",),
) -> Path:
    root = suite_dir.resolve()
    suite = load_evaluation_suite(root)
    if suite.legacy_tasks_root is None:
        raise ValueError("new case execution is not available in this M1 slice")
    tasks_root = (root / suite.legacy_tasks_root).resolve()
    tasks = load_suite(tasks_root)
    if case_ids is not None:
        requested = set(case_ids)
        tasks = tuple(task for task in tasks if task.id in requested)
        missing = requested - {task.id for task in tasks}
        if missing:
            raise ValueError(f"unknown evaluation cases: {sorted(missing)}")
    results = await EvaluationRunner(suite_root=tasks_root).run(tasks, baselines)
    return write_suite_report(
        output_root=output_root,
        run_id=run_id,
        suite_id=suite.id,
        agent_git_sha=agent_git_sha,
        results=results,
    )
