import json
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal, Protocol

from repairpilot.adapters.model.mock import ScriptedModelProvider
from repairpilot.domain.model import ModelResponse
from repairpilot.evaluation.baselines import (
    BaselineResult,
    EvaluationWorkspace,
    run_b0,
    run_b1,
    run_b2,
)
from repairpilot.evaluation.fixtures import PreparedFixture, prepare_fixture
from repairpilot.evaluation.models import EvaluationTask
from repairpilot.ports.model_provider import ModelProvider

BaselineName = Literal["b0", "b1", "b2"]


class EvaluationWorkspaceFactory(Protocol):
    async def create(self, fixture: PreparedFixture) -> EvaluationWorkspace: ...

    async def close(self, workspace: EvaluationWorkspace) -> None: ...


@dataclass(frozen=True, slots=True)
class EvaluationRun:
    suite: str
    baselines: tuple[BaselineName, ...]
    provider_profile: str
    provider_name: str
    model_name: str
    temperature: float
    started_at: datetime
    results: tuple[BaselineResult, ...]


class EvaluationRunner:
    def __init__(
        self,
        *,
        suite_root: Path,
        workspace_factory: EvaluationWorkspaceFactory,
        provider_factory: Callable[[str], ModelProvider] | None,
        started_at: datetime,
        temperature: float = 0.0,
    ) -> None:
        self._suite_root = suite_root
        self._workspace_factory = workspace_factory
        self._provider_factory = provider_factory
        self._started_at = started_at
        self._temperature = temperature

    async def run(
        self,
        tasks: Sequence[EvaluationTask],
        baselines: Sequence[BaselineName],
        *,
        provider_profile: str,
    ) -> EvaluationRun:
        results: list[BaselineResult] = []
        for task in tasks:
            for baseline in baselines:
                with tempfile.TemporaryDirectory(
                    prefix=f"repairpilot-eval-{task.id}-"
                ) as temporary:
                    fixture = prepare_fixture(
                        self._suite_root / task.id,
                        Path(temporary) / "fixture",
                    )
                    workspace = await self._workspace_factory.create(fixture)
                    try:
                        results.append(
                            await self._run_case(
                                workspace,
                                baseline,
                                provider_profile=provider_profile,
                            )
                        )
                    finally:
                        await self._workspace_factory.close(workspace)
        first_provider = next(
            (result for result in results if result.provider_name is not None),
            None,
        )
        return EvaluationRun(
            suite="v1",
            baselines=tuple(baselines),
            provider_profile=provider_profile,
            provider_name=(
                (first_provider.provider_name or provider_profile)
                if first_provider is not None
                else provider_profile
            ),
            model_name=(
                (first_provider.model_name or "unknown")
                if first_provider is not None
                else "unknown"
            ),
            temperature=self._temperature,
            started_at=self._started_at,
            results=tuple(results),
        )

    async def _run_case(
        self,
        workspace: EvaluationWorkspace,
        baseline: BaselineName,
        *,
        provider_profile: str,
    ) -> BaselineResult:
        if baseline == "b0":
            return await run_b0(workspace)
        if provider_profile == "mock":
            actions = (
                (workspace.fixture.task.single_prompt_action,)
                if baseline == "b1"
                else workspace.fixture.task.mock_actions
            )
            provider = ScriptedModelProvider(
                tuple(
                    ModelResponse(
                        content=action.model_dump_json(),
                        input_tokens=1,
                        output_tokens=1,
                        model="scripted",
                    )
                    for action in actions
                )
            )
        else:
            if self._provider_factory is None:
                raise ValueError("provider factory is required for real evaluation")
            provider = self._provider_factory(provider_profile)
        return (
            await run_b1(workspace, provider)
            if baseline == "b1"
            else await run_b2(workspace, provider)
        )


def write_reports(run: EvaluationRun, output_dir: Path) -> tuple[Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp = run.started_at.strftime("%Y%m%dT%H%M%SZ")
    safe_profile = run.provider_profile.replace("/", "-")
    json_path = output_dir / f"v1-{safe_profile}-{timestamp}.json"
    markdown_path = output_dir / f"v1-{safe_profile}-{timestamp}.md"
    payload = _report_payload(run)
    json_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    markdown_path.write_text(_markdown(run), encoding="utf-8")
    return json_path, markdown_path


def _report_payload(run: EvaluationRun) -> dict[str, object]:
    results = [
        {
            "task_id": result.task_id,
            "baseline": result.baseline,
            "status": result.status.value,
            "test_passed": result.test_passed,
            "patch_applied": result.patch_applied,
            "changed_files_correct": result.changed_files_correct,
            "failure_category": result.failure_category,
            "failure_code": result.failure_code,
            "patch_artifact_id": (
                str(result.patch_artifact_id) if result.patch_artifact_id else None
            ),
            "model_calls": result.model_calls,
            "tool_calls": result.tool_calls,
            "input_tokens": result.input_tokens,
            "output_tokens": result.output_tokens,
            "cost_usd": str(result.cost_usd) if result.cost_usd is not None else None,
            "duration_ms": result.duration_ms,
            "oracle": result.oracle,
            "provider_name": result.provider_name,
            "model_name": result.model_name,
            "trace": list(result.trace),
        }
        for result in run.results
    ]
    completed = sum(result.status.value == "COMPLETED" for result in run.results)
    costs = [result.cost_usd for result in run.results if result.cost_usd is not None]
    return {
        "suite": run.suite,
        "started_at": run.started_at.isoformat(),
        "provider": {
            "profile": run.provider_profile,
            "name": run.provider_name,
            "model": run.model_name,
            "temperature": run.temperature,
        },
        "baselines": list(run.baselines),
        "summary": {
            "total": len(run.results),
            "completed": completed,
            "completion_rate": completed / len(run.results) if run.results else 0.0,
            "input_tokens": sum(result.input_tokens for result in run.results),
            "output_tokens": sum(result.output_tokens for result in run.results),
            "cost_usd": str(sum(costs)) if costs else None,
        },
        "results": results,
    }


def _markdown(run: EvaluationRun) -> str:
    lines = [
        "# RepairPilot V1 Evaluation",
        "",
        f"- Provider: `{run.provider_name}` (`{run.provider_profile}`)",
        f"- Model: `{run.model_name}`",
        f"- Temperature: `{run.temperature}`",
        f"- Started: `{run.started_at.isoformat()}`",
        "",
        "| Task | Baseline | Status | Tests | Patch | Failure | Duration ms |",
        "|---|---|---|---|---|---|---|",
    ]
    for result in run.results:
        lines.append(
            f"| {result.task_id} | {result.baseline.upper()} | {result.status.value} | "
            f"{result.test_passed} | {result.patch_applied} | "
            f"{result.failure_category or '-'} | {result.duration_ms} |"
        )
    return "\n".join(lines) + "\n"
