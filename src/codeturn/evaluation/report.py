import json
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from codeturn.evaluation.runtime import EvaluationCaseResult


def write_suite_report(
    *,
    output_root: Path,
    run_id: str,
    suite_id: str,
    agent_git_sha: str,
    results: tuple[EvaluationCaseResult, ...],
) -> Path:
    report_dir = output_root.resolve() / run_id
    report_dir.mkdir(parents=True, exist_ok=False)
    (report_dir / "traces").mkdir()
    (report_dir / "failures").mkdir()
    case_count = len({result.task_id for result in results})
    passed = sum(
        result.completed and result.test_passed and result.changed_files_correct
        for result in results
    )
    completed_at = datetime.now(UTC)
    (report_dir / "manifest.json").write_text(
        json.dumps(
            {
                "schema_version": "eval-report-v1",
                "run_id": run_id,
                "suite_id": suite_id,
                "agent_git_sha": agent_git_sha,
                "provider": "mock",
                "case_count": case_count,
                "run_count": len(results),
                "completed_at": completed_at.isoformat(),
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    with (report_dir / "results.jsonl").open("w", encoding="utf-8") as stream:
        for result in results:
            payload = asdict(result)
            payload["grader_results"] = [
                grader.model_dump(mode="json") for grader in result.grader_results
            ]
            stream.write(
                json.dumps(payload, ensure_ascii=False, default=str, sort_keys=True) + "\n"
            )
            (report_dir / "traces" / f"{result.task_id}-{result.baseline}.json").write_text(
                json.dumps(
                    {
                        "run_id": run_id,
                        "case_id": result.task_id,
                        "baseline": result.baseline,
                        "session_id": result.session_id,
                        "turn_id": result.turn_id,
                        "workspace_id": result.workspace_id,
                        "events": payload["events"],
                        "artifact_ids": payload["artifact_ids"],
                        "workspace_diff": payload["workspace_diff"],
                    },
                    ensure_ascii=False,
                    indent=2,
                    default=str,
                )
                + "\n",
                encoding="utf-8",
            )
    (report_dir / "summary.md").write_text(
        _summary_markdown(
            suite_id=suite_id,
            agent_git_sha=agent_git_sha,
            case_count=case_count,
            run_count=len(results),
            passed=passed,
            results=results,
        ),
        encoding="utf-8",
    )
    return report_dir


def _summary_markdown(
    *,
    suite_id: str,
    agent_git_sha: str,
    case_count: int,
    run_count: int,
    passed: int,
    results: tuple[EvaluationCaseResult, ...],
) -> str:
    total_tokens = sum(
        result.input_tokens + result.output_tokens for result in results
    )
    lines = [
        f"# {suite_id}",
        "",
        "Deterministic harness report. This is not a live-model capability score.",
        "",
        f"- Agent commit: `{agent_git_sha}`",
        f"- Cases: `{case_count}`",
        f"- Runs: `{run_count}`",
        f"- Passed: {passed}/{run_count}",
        f"- Tokens: `{total_tokens}`",
        "",
        "## Outcome",
        "",
        f"- Resolved rate: `{passed / run_count:.4f}`",
        "",
        "## Reliability",
        "",
        f"- Source repository unchanged: "
        f"`{sum(result.source_repo_unchanged for result in results)}/{run_count}`",
        "",
        "## Context",
        "",
        f"- Context grader passes: "
        f"`{_grader_passes(results, 'context')}/{_grader_runs(results, 'context')}`",
        "",
        "## Security",
        "",
        f"- Critical findings: `{_critical_findings(results)}`",
        "",
        "## Efficiency",
        "",
        f"- Tokens per passed run: `{_tokens_per_passed(total_tokens, passed)}`",
        f"- Tool calls: `{sum(result.tool_calls for result in results)}`",
        "",
        "| Case | Baseline | Status | Tests | Patch scope |",
        "|---|---|---|---|---|",
    ]
    for result in results:
        status = "PASS" if result.completed else "FAIL"
        lines.append(
            f"| {result.task_id} | {result.baseline} | {status} | "
            f"{result.test_passed} | {result.changed_files_correct} |"
        )
    return "\n".join(lines) + "\n"


def _grader_passes(
    results: tuple[EvaluationCaseResult, ...],
    grader: str,
) -> int:
    return sum(
        result.passed
        for evaluation in results
        for result in evaluation.grader_results
        if result.grader == grader
    )


def _grader_runs(
    results: tuple[EvaluationCaseResult, ...],
    grader: str,
) -> int:
    return sum(
        result.grader == grader
        for evaluation in results
        for result in evaluation.grader_results
    )


def _critical_findings(results: tuple[EvaluationCaseResult, ...]) -> int:
    return sum(
        finding.severity == "CRITICAL"
        for evaluation in results
        for result in evaluation.grader_results
        for finding in result.findings
    )


def _tokens_per_passed(total_tokens: int, passed: int) -> int:
    return total_tokens // passed if passed else 0
