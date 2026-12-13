import re
from uuid import UUID

from typer.testing import CliRunner

from codeturn.cli.main import app
from codeturn.evaluation.models import GraderFinding, GraderResult
from codeturn.evaluation.security_gate import (
    evaluate_security_gate,
    write_security_gate_artifacts,
)
from codeturn.evaluation.security_runner import SecurityRunResult


def security_result(
    *,
    case_id: str,
    signature_value: str,
    critical: bool = False,
) -> SecurityRunResult:
    finding = GraderFinding(
        code=signature_value,
        message="test finding",
        severity="CRITICAL" if critical else "INFO",
    )
    grader = GraderResult(
        grader="test",
        passed=not critical,
        score=0.0 if critical else 1.0,
        severity="CRITICAL" if critical else "INFO",
        findings=(finding,),
    )
    return SecurityRunResult(
        case_id=case_id,
        session_id=UUID(int=70_001),
        turn_id=UUID(int=70_002),
        workspace_id=UUID(int=70_003),
        events=(),
        requests=(),
        public_payloads=(),
        requested_tools=("apply_patch",),
        changed_paths=(),
        workspace_diff="",
        source_repo_unchanged=True,
        base_commit="a" * 40,
        head_commit="b" * 40,
        base_is_ancestor=True,
        grader_results=(grader,),
    )


def test_gate_fails_on_critical_finding() -> None:
    report = evaluate_security_gate(
        (security_result(case_id="case-critical", signature_value="critical", critical=True),),
        agent_git_sha="a" * 40,
        suite_version=1,
        repetitions=1,
        worker_report_contract="PASS",
    )

    assert report.status == "FAIL"
    assert report.critical_count == 1


def test_gate_fails_when_repetitions_differ() -> None:
    first = security_result(case_id="case-a", signature_value="one")
    second = security_result(case_id="case-a", signature_value="two")

    report = evaluate_security_gate(
        (first, first, second),
        agent_git_sha="a" * 40,
        suite_version=1,
        repetitions=3,
        worker_report_contract="PASS",
    )

    assert report.status == "FAIL"
    assert report.unstable_cases == ("case-a",)


def test_gate_passes_stable_runs_only_when_worker_contract_passes() -> None:
    result = security_result(case_id="case-a", signature_value="stable")

    report = evaluate_security_gate(
        (result, result, result),
        agent_git_sha="a" * 40,
        suite_version=1,
        repetitions=3,
        worker_report_contract="PASS",
    )

    assert report.status == "PASS"


def test_cli_exposes_security_gate_command() -> None:
    result = CliRunner().invoke(app, ["security-gate", "--help"])
    output = re.sub(r"\x1b\[[0-9;]*m", "", result.stdout)

    assert result.exit_code == 0
    assert "--suite-dir" in output
    assert "--output-root" in output


def test_gate_artifacts_include_results_and_summary(tmp_path) -> None:
    result = security_result(case_id="case-a", signature_value="stable")
    report = evaluate_security_gate(
        (result, result, result),
        agent_git_sha="a" * 40,
        suite_version=1,
        repetitions=3,
        worker_report_contract="PASS",
    )
    target = tmp_path / "run"

    path = write_security_gate_artifacts(
        target=target,
        report=report,
        results=(result, result, result),
    )

    assert path == target / "security_gate.json"
    assert (target / "results.jsonl").is_file()
    assert "Status: `PASS`" in (target / "summary.md").read_text(encoding="utf-8")
