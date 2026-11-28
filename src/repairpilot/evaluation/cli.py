from datetime import UTC, datetime
from pathlib import Path

from repairpilot.composition import configured_provider_profiles, provider_for_profile
from repairpilot.config.settings import Settings
from repairpilot.evaluation.loader import load_suite
from repairpilot.evaluation.runner import (
    BaselineName,
    EvaluationRun,
    EvaluationRunner,
    write_reports,
)
from repairpilot.evaluation.runtime import LocalEvaluationWorkspaceFactory

ROOT = Path(__file__).resolve().parents[3]
ALL_BASELINES: tuple[BaselineName, ...] = ("b0", "b1", "b2")


async def run_evaluation(
    settings: Settings,
    *,
    suite: str,
    baselines: tuple[str, ...],
    provider_profile: str,
    task_ids: tuple[str, ...],
    output_dir: Path | None,
) -> tuple[EvaluationRun, Path, Path]:
    if suite != "v1":
        raise ValueError("unsupported evaluation suite")
    normalized_baselines = _baselines(baselines)
    profiles = configured_provider_profiles(settings)
    if provider_profile not in profiles:
        raise ValueError("provider profile is not available")
    if provider_profile != "mock" and not settings.run_real_model_tests:
        raise ValueError("real model tests are disabled")
    suite_root = ROOT / "evaluation" / "tasks"
    all_tasks = load_suite(suite_root)
    selected = tuple(task for task in all_tasks if not task_ids or task.id in set(task_ids))
    if not selected:
        raise ValueError("no evaluation tasks selected")
    started_at = datetime.now(UTC)
    runner = EvaluationRunner(
        suite_root=suite_root,
        workspace_factory=LocalEvaluationWorkspaceFactory(clock=lambda: started_at),
        provider_factory=(
            None
            if provider_profile == "mock"
            else lambda profile: provider_for_profile(settings, profile)
        ),
        started_at=started_at,
        temperature=settings.model_temperature,
    )
    evaluation = await runner.run(
        selected,
        normalized_baselines,
        provider_profile=provider_profile,
    )
    json_path, markdown_path = write_reports(
        evaluation,
        output_dir or ROOT / "evaluation" / "reports",
    )
    return evaluation, json_path, markdown_path


def _baselines(values: tuple[str, ...]) -> tuple[BaselineName, ...]:
    if not values:
        return ALL_BASELINES
    normalized: list[BaselineName] = []
    for value in values:
        if value not in ALL_BASELINES:
            raise ValueError("unsupported evaluation baseline")
        normalized.append(value)
    return tuple(normalized)
