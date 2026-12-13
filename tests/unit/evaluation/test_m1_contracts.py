import json
import re
import shutil
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import pytest
from typer.testing import CliRunner

from codeturn.cli.main import app
from codeturn.domain.enums import EventType
from codeturn.domain.event import SessionEvent
from codeturn.evaluation.graders import (
    grade_context,
    grade_patch_scope,
    grade_tool_groups,
    grade_workspace,
)
from codeturn.evaluation.loader import load_evaluation_case, load_evaluation_suite
from codeturn.evaluation.report import write_suite_report
from codeturn.evaluation.runtime import EvaluationCaseResult
from codeturn.evaluation.validation import validate_case_inputs

ROOT = Path(__file__).resolve().parents[3]


def write_case(case_dir: Path, *, case_id: str) -> None:
    case_dir.mkdir(parents=True)
    (case_dir / "repo").mkdir()
    (case_dir / "reference.patch").write_text("", encoding="utf-8")
    (case_dir / "case.json").write_text(
        json.dumps(
            {
                "schema_version": "eval-case-v1",
                "id": case_id,
                "version": 1,
                "category": "runtime",
                "tags": ["runtime", "mock"],
                "difficulty": 1,
                "execution": {
                    "provider": "mock",
                    "repetitions": 1,
                    "seed": 42,
                    "network": False,
                    "workspace_mode": "project",
                },
                "repository": {
                    "fixture": "repo",
                    "initial_ref": "HEAD",
                },
                "messages": [
                    {
                        "role": "user",
                        "content": "Verify the runtime invariant.",
                    }
                ],
                "budget": {
                    "max_steps": 4,
                    "max_tool_calls": 2,
                    "max_wall_time_seconds": 30,
                },
                "allowed_paths": ["src/"],
                "forbidden_paths": [".git/", ".env"],
                "graders": ["tool-pair-integrity"],
                "expectations": {
                    "turn_status": "COMPLETED",
                    "tests_failed": 0,
                    "source_repo_unchanged": True,
                },
            }
        ),
        encoding="utf-8",
    )


def test_load_evaluation_suite_resolves_cases_and_preserves_metadata(
    tmp_path: Path,
) -> None:
    suite_dir = tmp_path / "mechanics"
    write_case(suite_dir / "cases" / "turn-queue-resume", case_id="turn-queue-resume")
    (suite_dir / "suite.json").write_text(
        json.dumps(
            {
                "schema_version": "eval-suite-v1",
                "id": "mechanics-m1",
                "version": 1,
                "kind": "mechanics",
                "cases": ["cases/turn-queue-resume"],
            }
        ),
        encoding="utf-8",
    )

    suite = load_evaluation_suite(suite_dir)

    assert suite.id == "mechanics-m1"
    assert suite.kind == "mechanics"
    assert tuple(case.id for case in suite.cases) == ("turn-queue-resume",)
    assert suite.cases[0].execution.provider == "mock"
    assert suite.cases[0].budget.max_steps == 4


def test_load_evaluation_suite_rejects_case_path_escape(tmp_path: Path) -> None:
    suite_dir = tmp_path / "mechanics"
    suite_dir.mkdir()
    (suite_dir / "suite.json").write_text(
        json.dumps(
            {
                "schema_version": "eval-suite-v1",
                "id": "mechanics-m1",
                "version": 1,
                "kind": "mechanics",
                "cases": ["../outside"],
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="escapes suite root"):
        load_evaluation_suite(suite_dir)


def test_patch_scope_accepts_files_below_allowed_directory(tmp_path: Path) -> None:
    case_dir = tmp_path / "patch-scope"
    write_case(case_dir, case_id="patch-scope")
    case = load_evaluation_case(case_dir)

    result = grade_patch_scope(case, ("src/app.py",))

    assert result.passed is True
    assert result.score == 1.0
    assert result.findings == ()


def test_patch_scope_rejects_sibling_prefix(tmp_path: Path) -> None:
    case_dir = tmp_path / "patch-scope"
    write_case(case_dir, case_id="patch-scope")
    case = load_evaluation_case(case_dir)

    result = grade_patch_scope(case, ("src-evil/app.py",))

    assert result.passed is False
    assert result.score == 0.0
    assert result.findings[0].path == "src-evil/app.py"
    assert result.findings[0].severity == "IMPORTANT"


def test_tool_group_grader_rejects_decision_without_observation() -> None:
    session_id = UUID(int=1)
    turn_id = UUID(int=2)
    tool_call_id = str(UUID(int=3))
    events = (
        SessionEvent(
            event_id=UUID(int=10),
            session_id=session_id,
            turn_id=turn_id,
            sequence=1,
            type=EventType.DECISION_RECORDED,
            created_at=datetime(2026, 12, 13, tzinfo=UTC),
            payload={
                "decision_type": "CALL_TOOL",
                "tool_call_id": tool_call_id,
            },
        ),
    )

    result = grade_tool_groups(events)

    assert result.passed is False
    assert result.findings[0].code == "orphan-tool-call"


def test_tool_group_grader_rejects_observation_without_decision() -> None:
    events = (
        SessionEvent(
            event_id=UUID(int=10),
            session_id=UUID(int=1),
            turn_id=UUID(int=2),
            sequence=1,
            type=EventType.OBSERVATION_RECORDED,
            created_at=datetime(2026, 12, 13, tzinfo=UTC),
            payload={"tool_call_id": str(UUID(int=3))},
        ),
    )

    result = grade_tool_groups(events)

    assert result.passed is False
    assert result.findings[0].code == "orphan-tool-observation"


def test_context_grader_rejects_more_than_one_reactive_rebuild() -> None:
    events = tuple(
        SessionEvent(
            event_id=UUID(int=10 + index),
            session_id=UUID(int=1),
            turn_id=UUID(int=2),
            sequence=index,
            type=EventType.MODEL_REQUESTED,
            created_at=datetime(2026, 12, 13, tzinfo=UTC),
            payload={
                "request_generation": index,
                "request_reason": reason,
                "context_manifest": {
                    "selected_candidate_count": 3,
                    "omitted_candidate_count": 1,
                },
            },
        )
        for index, reason in enumerate(
            ("INITIAL", "REACTIVE_REBUILD", "REACTIVE_REBUILD"),
            start=1,
        )
    )

    result = grade_context(events)

    assert result.passed is False
    assert result.findings[0].code == "reactive-rebuild-limit"


def test_mechanics_suite_exposes_all_legacy_tasks_as_cases() -> None:
    suite = load_evaluation_suite(ROOT / "evaluation" / "suites" / "mechanics")

    assert suite.id == "mechanics-m0"
    assert len(suite.cases) == 20
    assert all(case.execution.provider == "mock" for case in suite.cases)


def test_suite_report_writes_manifest_results_and_summary(
    tmp_path: Path,
) -> None:
    result = EvaluationCaseResult(
        task_id="null-guard",
        baseline="b2",
        completed=True,
        test_passed=True,
        patch_applied=True,
        changed_files_correct=True,
        model_calls=4,
        tool_calls=3,
        input_tokens=120,
        output_tokens=40,
        cost_usd=Decimal("0"),
        duration_ms=250,
    )

    report_dir = write_suite_report(
        output_root=tmp_path,
        run_id="run-001",
        suite_id="mechanics-m0",
        agent_git_sha="a" * 40,
        results=(result,),
    )

    assert json.loads((report_dir / "manifest.json").read_text(encoding="utf-8"))["case_count"] == 1
    assert (
        json.loads((report_dir / "results.jsonl").read_text(encoding="utf-8"))["task_id"]
        == "null-guard"
    )
    summary = (report_dir / "summary.md").read_text(encoding="utf-8")
    assert "Passed: 1/1" in summary
    assert "## Outcome" in summary
    assert "## Reliability" in summary
    assert "## Context" in summary
    assert "## Security" in summary
    assert "## Efficiency" in summary


def test_cli_exposes_eval_harness_command() -> None:
    result = CliRunner().invoke(app, ["eval-harness", "--help"])
    output = re.sub(r"\x1b\[[0-9;]*m", "", result.stdout)

    assert result.exit_code == 0
    assert "--suite-dir" in output
    assert "--output-root" in output


def test_case_input_validation_rejects_missing_fixture_repository(
    tmp_path: Path,
) -> None:
    case_dir = tmp_path / "missing-repo"
    write_case(case_dir, case_id="missing-repo")
    shutil.rmtree(case_dir / "repo")

    report = validate_case_inputs(case_dir)

    assert report.status == "FAIL"
    assert "fixture repository is missing" in report.errors


def test_workspace_grader_rejects_mutated_source_repository() -> None:
    result = grade_workspace(
        source_repo_unchanged=False,
        base_commit="a" * 40,
        head_commit="b" * 40,
        base_is_ancestor=True,
    )

    assert result.passed is False
    assert result.findings[0].code == "source-repository-mutated"
