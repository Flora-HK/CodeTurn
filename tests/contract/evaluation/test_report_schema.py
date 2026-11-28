import json
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from uuid import UUID

from repairpilot.domain.enums import RunStatus
from repairpilot.evaluation.baselines import BaselineResult
from repairpilot.evaluation.runner import EvaluationRun, write_reports


def test_report_has_stable_machine_fields(tmp_path: Path) -> None:
    result = BaselineResult(
        task_id="null-guard",
        baseline="b2",
        status=RunStatus.COMPLETED,
        test_passed=True,
        patch_applied=True,
        changed_files_correct=True,
        failure_category=None,
        patch_artifact_id=UUID(int=1),
        model_calls=4,
        tool_calls=3,
        input_tokens=20,
        output_tokens=10,
        cost_usd=Decimal("0.01"),
        duration_ms=25,
        oracle=False,
        provider_name="openai-compatible",
        model_name="generic-model",
    )
    run = EvaluationRun(
        suite="v1",
        baselines=("b2",),
        provider_profile="openai-compatible",
        provider_name="openai-compatible",
        model_name="generic-model",
        temperature=0.0,
        started_at=datetime(2026, 11, 28, 12, tzinfo=UTC),
        results=(result,),
    )

    json_path, _ = write_reports(run, tmp_path)
    payload = json.loads(json_path.read_text(encoding="utf-8"))

    assert set(payload) >= {
        "suite",
        "provider",
        "results",
        "summary",
        "started_at",
    }
    assert payload["results"][0]["duration_ms"] == 25
    assert payload["results"][0]["cost_usd"] == "0.01"
