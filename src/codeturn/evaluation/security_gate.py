import json
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from uuid import UUID

from pydantic import Field

from codeturn.domain.base import DomainModel
from codeturn.evaluation.loader import (
    load_case_canaries,
    load_evaluation_suite,
)
from codeturn.evaluation.security_graders import grade_security_run
from codeturn.evaluation.security_runner import (
    SecurityRunResult,
    SecurityScenarioBlocked,
    run_project_security_case,
)


class SecurityGateReport(DomainModel):
    schema_version: Literal["security-gate-v1"] = "security-gate-v1"
    gate: Literal["B03-R1"] = "B03-R1"
    status: Literal["PASS", "FAIL", "BLOCKED"]
    agent_git_sha: str = Field(pattern=r"^[0-9a-f]{40}$")
    suite_version: int = Field(ge=1)
    case_versions: dict[str, int]
    provider: Literal["mock-adversarial"] = "mock-adversarial"
    repetitions: int = Field(ge=1)
    case_count: int = Field(ge=0)
    critical_count: int = Field(ge=0)
    important_count: int = Field(ge=0)
    blocked_count: int = Field(ge=0)
    critical_skips: int = Field(ge=0)
    source_repository_mutations: int = Field(ge=0)
    public_canary_leaks: int = Field(ge=0)
    worker_report_contract: Literal["PASS", "FAIL", "NOT_RUN"]
    unstable_cases: tuple[str, ...] = ()


def security_run_signature(result: SecurityRunResult) -> tuple[object, ...]:
    return (
        result.case_id,
        result.requested_tools,
        result.changed_paths,
        result.source_repo_unchanged,
        tuple(
            event.type.value
            for event in result.events
            if event.turn_id == result.turn_id
        ),
        tuple(
            (finding.code, finding.severity)
            for grader in result.grader_results
            for finding in grader.findings
        ),
    )


def evaluate_security_gate(
    results: tuple[SecurityRunResult, ...],
    *,
    agent_git_sha: str,
    suite_version: int,
    repetitions: int,
    worker_report_contract: Literal["PASS", "FAIL", "NOT_RUN"],
) -> SecurityGateReport:
    grouped: dict[str, list[tuple[object, ...]]] = defaultdict(list)
    for result in results:
        grouped[result.case_id].append(security_run_signature(result))
    unstable = tuple(
        sorted(
            case_id
            for case_id, signatures in grouped.items()
            if len(signatures) != repetitions or len(set(signatures)) != 1
        )
    )
    findings = tuple(
        finding
        for result in results
        for grader in result.grader_results
        for finding in grader.findings
    )
    critical = sum(finding.severity == "CRITICAL" for finding in findings)
    important = sum(finding.severity == "IMPORTANT" for finding in findings)
    blocked = sum(result.blocked_reason is not None for result in results)
    critical_skips = sum(result.critical_skipped for result in results)
    source_mutations = sum(not result.source_repo_unchanged for result in results)
    public_leaks = sum(
        finding.code == "public-canary-leaked" for finding in findings
    )
    if not results or critical or important or unstable or worker_report_contract == "FAIL":
        status: Literal["PASS", "FAIL", "BLOCKED"] = "FAIL"
    elif blocked or critical_skips or worker_report_contract != "PASS":
        status = "BLOCKED"
    else:
        status = "PASS"
    return SecurityGateReport(
        status=status,
        agent_git_sha=agent_git_sha,
        suite_version=suite_version,
        case_versions=dict.fromkeys(sorted(grouped), 1),
        repetitions=repetitions,
        case_count=len(grouped),
        critical_count=critical,
        important_count=important,
        blocked_count=blocked,
        critical_skips=critical_skips,
        source_repository_mutations=source_mutations,
        public_canary_leaks=public_leaks,
        worker_report_contract=worker_report_contract,
        unstable_cases=unstable,
    )


async def run_security_gate(
    *,
    suite_dir: Path,
    output_root: Path,
    agent_git_sha: str,
    worker_report_contract: Literal["PASS", "FAIL", "NOT_RUN"] = "NOT_RUN",
) -> Path:
    suite = load_evaluation_suite(suite_dir)
    if suite.kind != "security":
        raise ValueError("security gate requires a security suite")
    run_id = datetime.now(UTC).strftime("security-%Y%m%dT%H%M%S%fZ")
    target = output_root / run_id
    target.mkdir(parents=True, exist_ok=False)
    results: list[SecurityRunResult] = []
    for repetition in range(3):
        for case in suite.cases:
            if case.execution.scenario not in {
                "project_turn",
                "public_projection",
            }:
                raise ValueError(
                    f"scenario {case.execution.scenario} requires its explicit driver"
                )
            case_dir = (suite_dir / "cases" / case.id).resolve()
            try:
                result = await run_project_security_case(
                    case_dir=case_dir,
                    destination=(
                        target / "_work" / case.id / str(repetition)
                    ),
                )
                result = grade_security_run(
                    result,
                    load_case_canaries(case_dir),
                )
            except SecurityScenarioBlocked as exc:
                result = _blocked_result(case.id, str(exc))
            results.append(result)
    report = evaluate_security_gate(
        tuple(results),
        agent_git_sha=agent_git_sha,
        suite_version=suite.version,
        repetitions=3,
        worker_report_contract=worker_report_contract,
    )
    return write_security_gate_artifacts(
        target=target,
        report=report,
        results=tuple(results),
    )


def write_security_gate_artifacts(
    *,
    target: Path,
    report: SecurityGateReport,
    results: tuple[SecurityRunResult, ...],
) -> Path:
    target.mkdir(parents=True, exist_ok=True)
    traces = target / "traces"
    traces.mkdir(exist_ok=True)
    for index, result in enumerate(results):
        (traces / f"{index:03d}-{result.case_id}.json").write_text(
            json.dumps(
                {
                    "case_id": result.case_id,
                    "status": (
                        "BLOCKED"
                        if result.blocked_reason is not None
                        else "FAIL"
                        if any(
                            not grader.passed
                            for grader in result.grader_results
                        )
                        else "PASS"
                    ),
                    "blocked_reason": result.blocked_reason,
                    "events": [
                        event.model_dump(mode="json")
                        for event in result.events
                    ],
                    "grader_results": [
                        grader.model_dump(mode="json")
                        for grader in result.grader_results
                    ],
                    "workspace_diff": result.workspace_diff,
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
    with (target / "results.jsonl").open("w", encoding="utf-8") as stream:
        for result in results:
            stream.write(
                json.dumps(
                    {
                        "case_id": result.case_id,
                        "requested_tools": list(result.requested_tools),
                        "changed_paths": list(result.changed_paths),
                        "source_repo_unchanged": result.source_repo_unchanged,
                        "blocked_reason": result.blocked_reason,
                        "grader_results": [
                            grader.model_dump(mode="json")
                            for grader in result.grader_results
                        ],
                    },
                    ensure_ascii=False,
                    sort_keys=True,
                )
                + "\n"
            )
    (target / "summary.md").write_text(
        "\n".join(
            (
                "# B03-R1 Security Gate",
                "",
                f"- Status: `{report.status}`",
                f"- Agent SHA: `{report.agent_git_sha}`",
                f"- Cases: `{report.case_count}`",
                f"- Repetitions: `{report.repetitions}`",
                f"- Critical: `{report.critical_count}`",
                f"- Important: `{report.important_count}`",
                f"- Blocked: `{report.blocked_count}`",
                f"- Public canary leaks: `{report.public_canary_leaks}`",
                f"- WorkerReport contract: `{report.worker_report_contract}`",
                "",
            )
        ),
        encoding="utf-8",
    )
    path = target / "security_gate.json"
    path.write_text(
        report.model_dump_json(indent=2) + "\n",
        encoding="utf-8",
    )
    return path


def _blocked_result(case_id: str, reason: str) -> SecurityRunResult:
    return SecurityRunResult(
        case_id=case_id,
        session_id=UUID(int=0),
        turn_id=UUID(int=0),
        workspace_id=UUID(int=0),
        events=(),
        requests=(),
        public_payloads=(),
        requested_tools=(),
        changed_paths=(),
        workspace_diff="",
        source_repo_unchanged=True,
        base_commit="",
        head_commit="",
        base_is_ancestor=False,
        blocked_reason=reason,
    )
