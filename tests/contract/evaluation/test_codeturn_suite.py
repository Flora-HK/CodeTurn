from pathlib import Path

from codeturn.evaluation.loader import load_suite
from codeturn.evaluation.runtime import map_action

ROOT = Path(__file__).parents[3]


def test_existing_twenty_task_suite_loads_against_codeturn_contracts() -> None:
    tasks = load_suite(ROOT / "evaluation" / "tasks")
    assert len(tasks) == 20
    assert len({task.id for task in tasks}) == 20
    assert all(task.budget.max_steps > 0 for task in tasks)


def test_legacy_evaluation_actions_map_to_model_decisions() -> None:
    action = map_action(
        {
            "type": "TOOL_CALL",
            "tool_name": "read_file",
            "arguments": {"path": "solution.py"},
            "reason": "inspect",
        }
    )
    assert action["type"] == "CALL_TOOL"
    assert action["schema_version"] == "codeturn-v1"
