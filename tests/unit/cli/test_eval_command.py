import asyncio
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

import repairpilot.cli.main as cli
from repairpilot.config.settings import Settings
from repairpilot.evaluation.cli import run_evaluation
from repairpilot.evaluation.runner import EvaluationRun

NOW = datetime(2026, 11, 28, 12, tzinfo=UTC)


def test_eval_command_maps_arguments(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    captured: dict[str, object] = {}

    async def fake_run(settings: Settings, **kwargs: Any):
        _ = settings
        captured.update(kwargs)
        json_path = tmp_path / "report.json"
        markdown_path = tmp_path / "report.md"
        json_path.write_text("{}", encoding="utf-8")
        markdown_path.write_text("# report\n", encoding="utf-8")
        run = EvaluationRun(
            suite="v1",
            baselines=("b2",),
            provider_profile="mock",
            provider_name="mock",
            model_name="scripted",
            temperature=0.0,
            started_at=NOW,
            results=(),
        )
        return run, json_path, markdown_path

    monkeypatch.setattr(cli, "run_evaluation", fake_run)

    result = CliRunner().invoke(
        cli.app,
        [
            "eval",
            "--suite",
            "v1",
            "--baseline",
            "b2",
            "--provider-profile",
            "mock",
            "--task",
            "null-guard",
            "--output-dir",
            str(tmp_path),
        ],
    )

    assert result.exit_code == 0
    assert captured["baselines"] == ("b2",)
    assert captured["task_ids"] == ("null-guard",)
    assert str(tmp_path / "report.json") in result.stdout


def test_real_profile_is_disabled_without_explicit_gate(tmp_path: Path) -> None:
    settings = Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        environment="test",
        model_base_url="https://model.example/v1",
        model_api_key="secret-model-key",
        model_name="generic-model",
        run_real_model_tests=False,
    )

    with pytest.raises(ValueError, match="disabled") as captured:
        asyncio.run(
            run_evaluation(
                settings,
                suite="v1",
                baselines=("b2",),
                provider_profile="openai-compatible",
                task_ids=("null-guard",),
                output_dir=tmp_path,
            )
        )

    assert "secret-model-key" not in str(captured.value)
