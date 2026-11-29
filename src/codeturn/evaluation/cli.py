import json
from datetime import UTC, datetime
from pathlib import Path

from codeturn.evaluation.loader import load_suite
from codeturn.evaluation.runner import EvaluationRunner

ROOT = Path(__file__).resolve().parents[3]


async def run_evaluation(
    *,
    suite: str,
    baselines: tuple[str, ...],
    output_dir: Path | None = None,
) -> Path:
    if suite != "v1":
        raise ValueError("unsupported evaluation suite")
    tasks = load_suite(ROOT / "evaluation" / "tasks")
    results = await EvaluationRunner(suite_root=ROOT / "evaluation" / "tasks").run(
        tasks,
        baselines,
    )
    target = output_dir or ROOT / "evaluation" / "reports"
    target.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    path = target / f"codeturn-{suite}-{timestamp}.json"
    path.write_text(
        json.dumps(
            {
                "suite": suite,
                "completed": sum(result.completed for result in results),
                "total": len(results),
                "results": [
                    {
                        "task_id": result.task_id,
                        "baseline": result.baseline,
                        "completed": result.completed,
                        "test_passed": result.test_passed,
                        "patch_applied": result.patch_applied,
                        "changed_files_correct": result.changed_files_correct,
                        "model_calls": result.model_calls,
                        "tool_calls": result.tool_calls,
                        "input_tokens": result.input_tokens,
                        "output_tokens": result.output_tokens,
                        "cost_usd": str(result.cost_usd),
                        "duration_ms": result.duration_ms,
                    }
                    for result in results
                ],
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return path
