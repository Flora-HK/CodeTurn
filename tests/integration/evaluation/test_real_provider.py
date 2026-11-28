from pathlib import Path

import pytest

from repairpilot.config.settings import get_settings
from repairpilot.evaluation.cli import run_evaluation

pytestmark = pytest.mark.integration


def test_real_provider_completes_one_task(tmp_path: Path) -> None:
    settings = get_settings()
    if not settings.run_real_model_tests:
        pytest.skip("REPAIRPILOT_RUN_REAL_MODEL_TESTS is not enabled")
    missing = [
        name
        for name, value in (
            ("model_base_url", settings.model_base_url),
            ("model_api_key", settings.model_api_key),
            ("model_name", settings.model_name),
        )
        if value is None
    ]
    if missing:
        pytest.skip(f"real model configuration missing: {', '.join(missing)}")

    import asyncio

    evaluation, json_path, _ = asyncio.run(
        run_evaluation(
            settings,
            suite="v1",
            baselines=("b2",),
            provider_profile="openai-compatible",
            task_ids=("null-guard",),
            output_dir=tmp_path / "reports",
        )
    )

    assert len(evaluation.results) == 1
    assert evaluation.results[0].status.value == "COMPLETED"
    assert evaluation.results[0].test_passed is True
    assert evaluation.results[0].model_calls >= 1
    assert json_path.is_file()
