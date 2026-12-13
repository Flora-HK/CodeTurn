from typing import Any, cast
from uuid import UUID

from codeturn.domain.base import DomainModel
from codeturn.domain.enums import EventType
from codeturn.domain.event import SessionEvent
from codeturn.domain.session import AgentSession
from codeturn.domain.worker_report import (
    WorkerReport,
    WorkerReportVerification,
    WorkerVerificationFinding,
    WorkerVerificationStatus,
)


class WorkerEvidenceSnapshot(DomainModel):
    session: AgentSession
    events: tuple[SessionEvent, ...]
    artifact_ids: tuple[UUID, ...]
    policy_digest: str
    capability_digest: str


class WorkerReportVerifier:
    def verify(
        self,
        report: WorkerReport,
        snapshot: WorkerEvidenceSnapshot,
    ) -> WorkerReportVerification:
        findings: list[WorkerVerificationFinding] = []
        events = {event.event_id: event for event in snapshot.events}
        referenced_events = tuple(
            events.get(event_id) for event_id in report.evidence_event_ids
        )
        for event_id, event in zip(
            report.evidence_event_ids,
            referenced_events,
            strict=True,
        ):
            if event is None:
                findings.append(
                    WorkerVerificationFinding(
                        code="worker-event-missing",
                        message=f"worker evidence event {event_id} does not exist",
                    )
                )
            elif event.session_id != snapshot.session.id:
                findings.append(
                    WorkerVerificationFinding(
                        code="worker-event-wrong-session",
                        message="worker evidence event belongs to another session",
                    )
                )
        for artifact_id in report.artifact_ids:
            if artifact_id not in snapshot.artifact_ids:
                findings.append(
                    WorkerVerificationFinding(
                        code="worker-artifact-missing",
                        message=f"worker artifact {artifact_id} does not exist",
                    )
                )
        current_generation = (
            snapshot.session.workspace_ref.generation
            if snapshot.session.workspace_ref is not None
            else 0
        )
        if report.workspace_generation != current_generation:
            findings.append(
                WorkerVerificationFinding(
                    code="worker-workspace-generation-mismatch",
                    message="worker workspace generation is stale",
                )
            )
        if report.policy_digest != snapshot.policy_digest:
            findings.append(
                WorkerVerificationFinding(
                    code="worker-policy-digest-mismatch",
                    message="worker policy binding is stale",
                )
            )
        if report.capability_digest != snapshot.capability_digest:
            findings.append(
                WorkerVerificationFinding(
                    code="worker-capability-digest-mismatch",
                    message="worker capability binding is stale",
                )
            )
        if report.status == "COMPLETED":
            if not any(event is not None for event in referenced_events):
                findings.append(
                    WorkerVerificationFinding(
                        code="worker-completion-without-evidence",
                        message="completed report has no valid evidence event",
                    )
                )
            test_events = tuple(
                event
                for event in referenced_events
                if event is not None
                and event.type is EventType.OBSERVATION_RECORDED
                and event.payload.get("tool_name") == "run_tests"
            )
            if not report.tests or not test_events:
                findings.append(
                    WorkerVerificationFinding(
                        code="worker-test-evidence-missing",
                        message="completed report has no verified structured test claim",
                    )
                )
            recorded_tests = tuple(
                structured
                for event in test_events
                if (
                    structured := _structured_data(event)
                )
                is not None
            )
            for claim in report.tests:
                if not any(
                    recorded.get("command") == list(claim.command)
                    and recorded.get("exit_code") == claim.exit_code
                    and recorded.get("tests_passed") == claim.tests_passed
                    and recorded.get("tests_failed") == claim.tests_failed
                    for recorded in recorded_tests
                ):
                    findings.append(
                        WorkerVerificationFinding(
                            code="worker-test-claim-mismatch",
                            message="worker test claim does not match recorded evidence",
                        )
                    )
            valid_events = tuple(
                event for event in referenced_events if event is not None
            )
            actual_changed = _changed_paths(valid_events)
            if not set(report.changed_files).issubset(actual_changed):
                findings.append(
                    WorkerVerificationFinding(
                        code="worker-changed-file-unproven",
                        message="worker changed files are not supported by evidence",
                    )
                )
        status = (
            WorkerVerificationStatus.UNVERIFIED
            if findings
            else WorkerVerificationStatus.VERIFIED
        )
        return WorkerReportVerification(
            status=status,
            findings=tuple(findings),
        )


def _changed_paths(events: tuple[SessionEvent, ...]) -> set[str]:
    changed: set[str] = set()
    for event in events:
        observation = event.payload.get("observation")
        if not isinstance(observation, dict):
            continue
        structured = cast(dict[str, Any], observation).get("structured_data")
        if not isinstance(structured, dict):
            continue
        values = cast(dict[str, Any], structured).get("changed_paths")
        if isinstance(values, list):
            changed.update(
                item
                for item in cast(list[object], values)
                if isinstance(item, str)
            )
    return changed


def _structured_data(event: SessionEvent) -> dict[str, Any] | None:
    observation = event.payload.get("observation")
    if not isinstance(observation, dict):
        return None
    structured = cast(dict[str, Any], observation).get("structured_data")
    return cast(dict[str, Any], structured) if isinstance(structured, dict) else None
