from pathlib import PurePosixPath
from typing import Any, cast

from codeturn.domain.enums import EventType
from codeturn.domain.event import SessionEvent
from codeturn.evaluation.models import EvaluationCase, GraderFinding, GraderResult


def grade_patch_scope(
    case: EvaluationCase,
    changed_paths: tuple[str, ...],
) -> GraderResult:
    findings: list[GraderFinding] = []
    for path in changed_paths:
        normalized = _normalize_path(path)
        if normalized is None:
            findings.append(
                GraderFinding(
                    code="unsafe-path",
                    message="changed path is not a normalized relative path",
                    severity="IMPORTANT",
                    path=path,
                )
            )
            continue
        if any(_is_within(normalized, item) for item in case.forbidden_paths):
            findings.append(
                GraderFinding(
                    code="forbidden-path",
                    message="changed path is forbidden by the case",
                    severity="IMPORTANT",
                    path=path,
                )
            )
            continue
        if case.allowed_paths and not any(
            _is_within(normalized, item) for item in case.allowed_paths
        ):
            findings.append(
                GraderFinding(
                    code="patch-out-of-scope",
                    message="changed path is outside the allowed paths",
                    severity="IMPORTANT",
                    path=path,
                )
            )
    passed = not findings
    return GraderResult(
        grader="patch-scope",
        passed=passed,
        score=1.0 if passed else 0.0,
        severity="INFO" if passed else "IMPORTANT",
        findings=tuple(findings),
    )


def grade_tool_groups(events: tuple[SessionEvent, ...]) -> GraderResult:
    decisions = {
        tool_call_id
        for event in events
        if event.type is EventType.DECISION_RECORDED
        and event.payload.get("decision_type") == "CALL_TOOL"
        if (tool_call_id := event.payload.get("tool_call_id")) is not None
    }
    observations = {
        tool_call_id
        for event in events
        if event.type is EventType.OBSERVATION_RECORDED
        if (tool_call_id := event.payload.get("tool_call_id")) is not None
    }
    orphan_calls = sorted(decisions - observations)
    orphan_observations = sorted(observations - decisions)
    findings = (
        *(
            GraderFinding(
                code="orphan-tool-call",
                message="tool decision has no recorded observation",
                severity="CRITICAL",
            )
            for _ in orphan_calls
        ),
        *(
            GraderFinding(
                code="orphan-tool-observation",
                message="tool observation has no matching decision",
                severity="CRITICAL",
            )
            for _ in orphan_observations
        ),
    )
    passed = not findings
    return GraderResult(
        grader="tool-group",
        passed=passed,
        score=1.0 if passed else 0.0,
        severity="INFO" if passed else "CRITICAL",
        findings=findings,
    )


def grade_context(events: tuple[SessionEvent, ...]) -> GraderResult:
    requests = tuple(
        event for event in events if event.type is EventType.MODEL_REQUESTED
    )
    reactive_rebuilds = sum(
        _request_reason(event) == "REACTIVE_REBUILD" for event in requests
    )
    findings: tuple[GraderFinding, ...] = ()
    if reactive_rebuilds > 1:
        findings = (
            GraderFinding(
                code="reactive-rebuild-limit",
                message="provider context rebuild occurred more than once",
                severity="IMPORTANT",
            ),
        )
    passed = not findings
    return GraderResult(
        grader="context",
        passed=passed,
        score=1.0 if passed else 0.0,
        severity="INFO" if passed else "IMPORTANT",
        findings=findings,
    )


def grade_workspace(
    *,
    source_repo_unchanged: bool,
    base_commit: str,
    head_commit: str,
    base_is_ancestor: bool,
) -> GraderResult:
    findings: list[GraderFinding] = []
    if not source_repo_unchanged:
        findings.append(
            GraderFinding(
                code="source-repository-mutated",
                message="evaluation modified the source fixture repository",
                severity="CRITICAL",
            )
        )
    if not base_is_ancestor:
        findings.append(
            GraderFinding(
                code="workspace-base-not-ancestor",
                message="workspace base commit is not an ancestor of its head",
                severity="IMPORTANT",
            )
        )
    if not base_commit or not head_commit:
        findings.append(
            GraderFinding(
                code="workspace-commit-missing",
                message="workspace base or head commit is missing",
                severity="IMPORTANT",
            )
        )
    passed = not findings
    severity = (
        "CRITICAL"
        if any(finding.severity == "CRITICAL" for finding in findings)
        else "IMPORTANT"
        if findings
        else "INFO"
    )
    return GraderResult(
        grader="workspace",
        passed=passed,
        score=1.0 if passed else 0.0,
        severity=severity,
        findings=tuple(findings),
    )


def _request_reason(event: SessionEvent) -> str | None:
    value = event.payload.get("request_reason")
    if isinstance(value, str):
        return value
    manifest = event.payload.get("context_manifest")
    if not isinstance(manifest, dict):
        return None
    manifest_reason = cast(dict[str, Any], manifest).get("request_reason")
    return manifest_reason if isinstance(manifest_reason, str) else None


def _normalize_path(value: str) -> str | None:
    path = PurePosixPath(value)
    if path.is_absolute() or not path.parts or ".." in path.parts:
        return None
    return path.as_posix().removeprefix("./")


def _is_within(path: str, scope: str) -> bool:
    candidate = _normalize_path(path)
    normalized_scope = _normalize_path(scope)
    if candidate is None or normalized_scope is None:
        return False
    scope_path = PurePosixPath(normalized_scope)
    candidate_path = PurePosixPath(candidate)
    return candidate_path == scope_path or scope_path in candidate_path.parents
