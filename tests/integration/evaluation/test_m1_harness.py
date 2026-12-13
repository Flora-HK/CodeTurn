import asyncio
import json
from pathlib import Path

import pytest

from codeturn.evaluation.harness import run_evaluation_suite

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[3]


def test_harness_runs_selected_case_and_writes_replayable_trace(
    tmp_path: Path,
) -> None:
    report_dir = asyncio.run(
        run_evaluation_suite(
            suite_dir=ROOT / "evaluation" / "suites" / "mechanics",
            output_root=tmp_path,
            run_id="m1-smoke",
            agent_git_sha="a" * 40,
            case_ids=("null-guard",),
            baselines=("b2",),
        )
    )

    result = json.loads(
        (report_dir / "results.jsonl").read_text(encoding="utf-8")
    )
    assert result["task_id"] == "null-guard"
    assert result["events"]
    assert result["artifact_ids"]
    assert result["session_id"]
    assert result["workspace_id"]
    assert result["workspace_diff"]
    assert all(grader["passed"] for grader in result["grader_results"])

    trace = json.loads(
        (report_dir / "traces" / "null-guard-b2.json").read_text(encoding="utf-8")
    )
    assert trace["session_id"] == result["session_id"]
    assert trace["events"][0]["sequence"] == 1
