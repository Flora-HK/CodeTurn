from pathlib import Path

import pytest

from repairpilot.config.settings import Settings
from repairpilot.evaluation.cli import run_evaluation

pytestmark = pytest.mark.integration


def test_full_mock_suite_uses_real_docker(tmp_path: Path) -> None:
    settings = Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        environment="test",
    )

    import asyncio

    evaluation, json_path, markdown_path = asyncio.run(
        run_evaluation(
            settings,
            suite="v1",
            baselines=("b0", "b1", "b2"),
            provider_profile="mock",
            task_ids=(),
            output_dir=tmp_path / "reports",
        )
    )

    assert len(evaluation.results) == 60
    assert all(result.status.value == "COMPLETED" for result in evaluation.results)
    assert json_path.is_file()
    assert markdown_path.is_file()
