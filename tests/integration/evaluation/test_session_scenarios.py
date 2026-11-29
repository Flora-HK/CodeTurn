from pathlib import Path

import pytest

from codeturn.evaluation.loader import load_suite
from codeturn.evaluation.runner import EvaluationRunner

pytestmark = pytest.mark.integration
ROOT = Path(__file__).parents[3]


def test_codeturn_mock_evaluation_repairs_a_fixture() -> None:
    task = next(
        item for item in load_suite(ROOT / "evaluation" / "tasks") if item.id == "null-guard"
    )
    result = __import__("asyncio").run(
        EvaluationRunner(suite_root=ROOT / "evaluation" / "tasks").run(
            (task,),
            ("b2",),
        )
    )[0]

    assert result.completed
    assert result.test_passed
    assert result.patch_applied
    assert result.changed_files_correct
