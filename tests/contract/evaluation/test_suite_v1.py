from pathlib import Path

from repairpilot.evaluation.loader import load_suite
from repairpilot.evaluation.models import EvaluationCategory

ROOT = Path(__file__).resolve().parents[3]
TASK_ROOT = ROOT / "evaluation" / "tasks"

EXPECTED_IDS = {
    "null-guard",
    "off-by-one",
    "missing-return",
    "exception-fallback",
    "empty-input",
    "dict-default",
    "string-normalization",
    "date-boundary",
    "validation-contract",
    "pagination-limit",
    "api-status-code",
    "api-json-shape",
    "parse-integer",
    "transform-records",
    "stable-dedup",
    "decimal-rounding",
    "retry-boundary",
    "refactor-behavior",
    "multi-file-dependency",
    "regression-existing-test",
}


def test_v1_suite_has_exactly_twenty_valid_tasks() -> None:
    tasks = load_suite(TASK_ROOT)

    assert {task.id for task in tasks} == EXPECTED_IDS
    assert len(tasks) == 20
    assert len({task.category for task in tasks}) >= 6
    assert EvaluationCategory.REGRESSION in {task.category for task in tasks}
    for task in tasks:
        assert (TASK_ROOT / task.id / "reference.patch").stat().st_size > 0
        assert len(task.mock_actions) >= 2


def test_v1_task_ids_are_stable_and_directories_match() -> None:
    directories = {path.name for path in TASK_ROOT.iterdir() if path.is_dir()}
    assert directories == EXPECTED_IDS
