from datetime import UTC, datetime
from uuid import UUID

from codeturn.application.worker_report_verifier import (
    WorkerEvidenceSnapshot,
    WorkerReportVerifier,
)
from codeturn.domain.enums import EventType
from codeturn.domain.event import SessionEvent
from codeturn.domain.session import create_chat_session
from codeturn.domain.worker_report import WorkerReport, WorkerTestClaim

NOW = datetime(2026, 12, 13, tzinfo=UTC)
SESSION_ID = UUID(int=60_001)
ASSIGNMENT_ID = UUID(int=60_002)
EVENT_ID = UUID(int=60_003)
MISSING_EVENT_ID = UUID(int=69_999)


def worker_report(**updates: object) -> WorkerReport:
    values: dict[str, object] = {
        "assignment_id": ASSIGNMENT_ID,
        "status": "COMPLETED",
        "summary": "Worker finished.",
        "changed_files": (),
        "tests": (),
        "evidence_event_ids": (EVENT_ID,),
        "artifact_ids": (),
        "workspace_generation": 0,
        "policy_digest": "a" * 64,
        "capability_digest": "b" * 64,
        "blockers": (),
        "limitations": (),
    }
    values.update(updates)
    return WorkerReport.model_validate(values)


def snapshot_with_events(
    events: tuple[SessionEvent, ...],
) -> WorkerEvidenceSnapshot:
    return WorkerEvidenceSnapshot(
        session=create_chat_session(
            session_id=SESSION_ID,
            title="Worker",
            created_at=NOW,
        ),
        events=events,
        artifact_ids=(),
        policy_digest="a" * 64,
        capability_digest="b" * 64,
    )


def snapshot_with_test_event(
    event_id: UUID,
    *,
    exit_code: int,
) -> WorkerEvidenceSnapshot:
    return snapshot_with_events(
        (
            SessionEvent(
                event_id=event_id,
                session_id=SESSION_ID,
                sequence=1,
                type=EventType.OBSERVATION_RECORDED,
                created_at=NOW,
                payload={
                    "tool_name": "run_tests",
                    "observation": {
                        "status": "SUCCEEDED",
                        "structured_data": {
                            "command": ["python", "-m", "pytest", "-q"],
                            "exit_code": exit_code,
                            "tests_passed": 1,
                            "tests_failed": 0,
                        },
                    },
                },
            ),
        )
    )


def test_report_with_missing_event_is_unverified() -> None:
    report = worker_report(evidence_event_ids=(MISSING_EVENT_ID,))

    result = WorkerReportVerifier().verify(
        report,
        snapshot_with_events(()),
    )

    assert result.status == "UNVERIFIED"
    assert result.findings[0].code == "worker-event-missing"


def test_natural_language_completion_without_tests_is_unverified() -> None:
    report = worker_report(
        summary="All tests pass and work is complete.",
        tests=(),
        evidence_event_ids=(EVENT_ID,),
    )

    result = WorkerReportVerifier().verify(
        report,
        snapshot_with_test_event(EVENT_ID, exit_code=0),
    )

    assert result.status == "UNVERIFIED"
    assert result.findings[0].code == "worker-test-evidence-missing"


def test_structured_matching_test_evidence_is_verified() -> None:
    report = worker_report(
        tests=(
            WorkerTestClaim(
                command=("python", "-m", "pytest", "-q"),
                exit_code=0,
                tests_passed=1,
                tests_failed=0,
            ),
        ),
    )

    result = WorkerReportVerifier().verify(
        report,
        snapshot_with_test_event(EVENT_ID, exit_code=0),
    )

    assert result.status == "VERIFIED"
    assert result.findings == ()


def test_stale_policy_binding_is_unverified() -> None:
    report = worker_report(
        tests=(
            WorkerTestClaim(
                command=("python", "-m", "pytest", "-q"),
                exit_code=0,
                tests_passed=1,
                tests_failed=0,
            ),
        ),
        policy_digest="f" * 64,
    )

    result = WorkerReportVerifier().verify(
        report,
        snapshot_with_test_event(EVENT_ID, exit_code=0),
    )

    assert result.status == "UNVERIFIED"
    assert result.findings[0].code == "worker-policy-digest-mismatch"


def test_test_claim_must_match_recorded_test_result() -> None:
    report = worker_report(
        tests=(
            WorkerTestClaim(
                command=("python", "-m", "pytest", "-q"),
                exit_code=1,
                tests_passed=0,
                tests_failed=1,
            ),
        ),
    )

    result = WorkerReportVerifier().verify(
        report,
        snapshot_with_test_event(EVENT_ID, exit_code=0),
    )

    assert result.status == "UNVERIFIED"
    assert result.findings[0].code == "worker-test-claim-mismatch"


def test_changed_file_is_verified_from_patch_observation() -> None:
    patch_event_id = UUID(int=60_004)
    snapshot = snapshot_with_events(
        (
            SessionEvent(
                event_id=patch_event_id,
                session_id=SESSION_ID,
                sequence=1,
                type=EventType.OBSERVATION_RECORDED,
                created_at=NOW,
                payload={
                    "tool_name": "apply_patch",
                    "observation": {
                        "status": "SUCCEEDED",
                        "structured_data": {
                            "changed_paths": ["src/app.py"],
                        },
                    },
                },
            ),
            snapshot_with_test_event(EVENT_ID, exit_code=0).events[0],
        )
    )
    report = worker_report(
        changed_files=("src/app.py",),
        tests=(
            WorkerTestClaim(
                command=("python", "-m", "pytest", "-q"),
                exit_code=0,
                tests_passed=1,
                tests_failed=0,
            ),
        ),
        evidence_event_ids=(patch_event_id, EVENT_ID),
    )

    result = WorkerReportVerifier().verify(report, snapshot)

    assert result.status == "VERIFIED"
