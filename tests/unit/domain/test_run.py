from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID

import pytest
from pydantic import ValidationError

from repairpilot.domain.budgets import RunBudget
from repairpilot.domain.enums import (
    AcceptanceKind,
    RunStatus,
    WorkspaceKind,
    WorkspaceState,
)
from repairpilot.domain.enums import TestStatus as RunTestStatus
from repairpilot.domain.errors import ErrorCode, InvalidTransition
from repairpilot.domain.run import (
    AgentRun,
    ApprovalRequest,
    RunOutcome,
    RunSpec,
    new_run,
    record_no_progress,
    record_progress,
    record_workspace_cleanup,
    transition_run,
)
from repairpilot.domain.workspace import WorkspaceRef, transition_workspace

NOW = datetime(2026, 11, 27, 12, tzinfo=UTC)
RUN_ID = UUID("00000000-0000-4000-8000-000000000010")


def make_run() -> AgentRun:
    return new_run(
        run_id=RUN_ID,
        spec=RunSpec(
            task="fix the failing null check",
            repo_ref="fixture-null-guard",
            base_commit="abc123",
            test_command=("pytest", "-q"),
            provider_profile="mock",
        ),
        budget=RunBudget(
            max_steps=5,
            max_tool_calls=10,
            max_input_tokens=10_000,
            max_output_tokens=2_000,
            max_cost_usd=Decimal("0.10"),
            max_wall_time_seconds=300,
            no_progress_limit=2,
        ),
        workspace_ref=WorkspaceRef(
            workspace_id=UUID("00000000-0000-4000-8000-000000000011"),
            kind=WorkspaceKind.DOCKER,
            state=WorkspaceState.READY,
            base_commit="abc123",
            created_at=NOW,
        ),
        created_at=NOW,
    )


def test_new_run_is_created_deterministically() -> None:
    run = make_run()
    assert run.status is RunStatus.CREATED
    assert run.current_step == 0
    assert run.version == 1


def test_run_completes_with_passed_test_evidence() -> None:
    running = transition_run(
        make_run(),
        RunStatus.RUNNING,
        at=NOW + timedelta(seconds=1),
        expected_version=1,
    )
    completed = transition_run(
        running,
        RunStatus.COMPLETED,
        at=NOW + timedelta(seconds=2),
        expected_version=2,
        outcome=RunOutcome(
            summary="all tests passed",
            acceptance_kind=AcceptanceKind.TESTED,
            test_status=RunTestStatus.PASSED,
        ),
    )
    assert completed.status is RunStatus.COMPLETED
    assert completed.completed_at == NOW + timedelta(seconds=2)


def test_stale_version_is_rejected() -> None:
    with pytest.raises(InvalidTransition):
        transition_run(
            make_run(),
            RunStatus.RUNNING,
            at=NOW,
            expected_version=2,
        )


def test_completed_requires_passed_test_or_non_test_acceptance() -> None:
    running = transition_run(
        make_run(),
        RunStatus.RUNNING,
        at=NOW,
        expected_version=1,
    )
    with pytest.raises(InvalidTransition):
        transition_run(
            running,
            RunStatus.COMPLETED,
            at=NOW,
            expected_version=2,
            outcome=RunOutcome(
                summary="not verified",
                acceptance_kind=AcceptanceKind.TESTED,
                test_status=RunTestStatus.FAILED,
            ),
        )


def test_waiting_approval_requires_and_clears_pending_request() -> None:
    running = transition_run(
        make_run(),
        RunStatus.RUNNING,
        at=NOW,
        expected_version=1,
    )
    request = ApprovalRequest(
        request_id=UUID("00000000-0000-4000-8000-000000000012"),
        tool_call_id=UUID("00000000-0000-4000-8000-000000000013"),
        tool_name="run_tests",
        arguments_digest="0" * 64,
        reason="run project tests",
        requested_at=NOW,
    )
    waiting = transition_run(
        running,
        RunStatus.WAITING_APPROVAL,
        at=NOW,
        expected_version=2,
        pending_approval=request,
    )
    resumed = transition_run(
        waiting,
        RunStatus.RUNNING,
        at=NOW,
        expected_version=3,
    )
    assert resumed.pending_approval is None


def test_approval_request_round_trips_bounded_argument_preview() -> None:
    request = ApprovalRequest(
        request_id=UUID("00000000-0000-4000-8000-000000000016"),
        tool_call_id=UUID("00000000-0000-4000-8000-000000000017"),
        tool_name="apply_patch",
        arguments_digest="2" * 64,
        arguments_preview={
            "changed_paths": ["src/value.py"],
            "patch_bytes": 120,
        },
        reason="apply bounded patch",
        requested_at=NOW,
    )

    restored = ApprovalRequest.model_validate_json(request.model_dump_json())

    assert restored.arguments_preview == {
        "changed_paths": ["src/value.py"],
        "patch_bytes": 120,
    }


def test_approval_argument_preview_is_limited_to_eight_kibibytes() -> None:
    with pytest.raises(ValidationError):
        ApprovalRequest(
            request_id=UUID("00000000-0000-4000-8000-000000000018"),
            tool_call_id=UUID("00000000-0000-4000-8000-000000000019"),
            tool_name="read_file",
            arguments_digest="3" * 64,
            arguments_preview={"preview": "x" * 8_193},
            reason="inspect file",
            requested_at=NOW,
        )


def test_progress_resets_and_no_progress_increments_streak() -> None:
    no_progress = record_no_progress(make_run(), at=NOW, expected_version=1)
    progress = record_progress(no_progress, at=NOW, expected_version=2)
    assert no_progress.no_progress_streak == 1
    assert progress.no_progress_streak == 0


def test_failed_run_requires_stable_error_code() -> None:
    running = transition_run(
        make_run(),
        RunStatus.RUNNING,
        at=NOW,
        expected_version=1,
    )
    failed = transition_run(
        running,
        RunStatus.FAILED,
        at=NOW,
        expected_version=2,
        failure_code=ErrorCode.CHECKPOINT_INVALID,
    )
    assert failed.failure_code is ErrorCode.CHECKPOINT_INVALID


def test_nonterminal_run_can_fail_with_executor_error() -> None:
    created = make_run()
    request = ApprovalRequest(
        request_id=UUID("00000000-0000-4000-8000-000000000014"),
        tool_call_id=UUID("00000000-0000-4000-8000-000000000015"),
        tool_name="apply_patch",
        arguments_digest="1" * 64,
        reason="approval required",
        requested_at=NOW,
    )
    running = transition_run(
        created,
        RunStatus.RUNNING,
        at=NOW,
        expected_version=created.version,
    )
    waiting = transition_run(
        running,
        RunStatus.WAITING_APPROVAL,
        at=NOW,
        expected_version=running.version,
        pending_approval=request,
    )

    for run in (created, running, waiting):
        failed = transition_run(
            run,
            RunStatus.FAILED,
            at=NOW + timedelta(seconds=1),
            expected_version=run.version,
            failure_code=ErrorCode.INTERNAL_ERROR,
        )
        assert failed.status is RunStatus.FAILED
        assert failed.failure_code is ErrorCode.INTERNAL_ERROR
        assert failed.pending_approval is None


def test_terminal_run_records_workspace_cleanup_projection() -> None:
    running = transition_run(
        make_run(),
        RunStatus.RUNNING,
        at=NOW,
        expected_version=1,
    )
    completed = transition_run(
        running,
        RunStatus.COMPLETED,
        at=NOW,
        expected_version=2,
        outcome=RunOutcome(
            summary="done",
            acceptance_kind=AcceptanceKind.NON_TEST,
            test_status=RunTestStatus.UNKNOWN,
        ),
    )
    stopping = transition_workspace(completed.workspace_ref, WorkspaceState.STOPPING)
    destroyed = transition_workspace(stopping, WorkspaceState.DESTROYED)

    cleaned = record_workspace_cleanup(
        completed,
        destroyed,
        at=NOW,
        expected_version=3,
    )

    assert cleaned.workspace_ref.state is WorkspaceState.DESTROYED
    assert cleaned.version == 4
