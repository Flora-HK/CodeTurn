from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from repairpilot.api.projections import event_response, run_response
from repairpilot.domain.actions import ToolCallAction
from repairpilot.domain.budgets import RunBudget
from repairpilot.domain.enums import (
    AcceptanceKind,
    RunStatus,
    WorkspaceKind,
    WorkspaceState,
)
from repairpilot.domain.enums import TestStatus as RunTestStatus
from repairpilot.domain.events import (
    ActionParsedEvent,
    ActionParsedPayload,
    ApprovalRequestedEvent,
    ApprovalRequestedPayload,
)
from repairpilot.domain.run import RunOutcome, RunSpec, new_run
from repairpilot.domain.workspace import WorkspaceRef

NOW = datetime(2026, 11, 28, 12, tzinfo=UTC)
RUN_ID = UUID(int=10_001)


def run():
    return new_run(
        run_id=RUN_ID,
        spec=RunSpec(
            task="fix the failing null check " * 100,
            repo_ref="fixture-null-guard",
            base_commit="abc123",
            test_command=("pytest", "-q"),
            allowed_paths=("src/",),
            provider_profile="mock",
        ),
        budget=RunBudget(
            max_steps=4,
            max_tool_calls=4,
            max_input_tokens=10_000,
            max_output_tokens=2_000,
            max_cost_usd=Decimal("1.00"),
            max_wall_time_seconds=3_600,
            no_progress_limit=2,
        ),
        workspace_ref=WorkspaceRef(
            workspace_id=UUID(int=10_002),
            kind=WorkspaceKind.DOCKER,
            state=WorkspaceState.READY,
            base_commit="abc123",
            created_at=NOW,
        ),
        created_at=NOW,
    ).model_copy(
        update={
            "status": RunStatus.COMPLETED,
            "completed_at": NOW,
            "outcome": RunOutcome(
                summary="verified",
                acceptance_kind=AcceptanceKind.TESTED,
                test_status=RunTestStatus.PASSED,
            ),
        }
    )


def test_run_projection_is_bounded_and_hides_internal_paths() -> None:
    projected = run_response(run())
    dumped = projected.model_dump()

    assert len(projected.task_summary) <= 500
    assert dumped["workspace_state"] == "READY"
    assert "fix the failing null check" in projected.task_summary
    assert "C:\\" not in str(dumped)
    assert "workspace_id" not in dumped


def test_action_event_projection_omits_tool_arguments() -> None:
    event = ActionParsedEvent(
        event_id=UUID(int=10_003),
        run_id=RUN_ID,
        sequence=1,
        created_at=NOW,
        payload=ActionParsedPayload(
            step=0,
            action=ToolCallAction(
                tool_name="apply_patch",
                arguments={
                    "unified_diff": (
                        "diff --git a/secret.py b/secret.py\n--- a/secret.py\n+++ b/secret.py\n"
                    )
                },
                reason="apply private patch",
            ),
        ),
    )

    projected = event_response(event)

    assert projected.payload["action_type"] == "TOOL_CALL"
    assert projected.payload["tool_name"] == "apply_patch"
    assert "unified_diff" not in projected.payload
    assert "diff --git" not in projected.model_dump_json()


def test_approval_event_projection_uses_only_bounded_safe_preview() -> None:
    event = ApprovalRequestedEvent(
        event_id=UUID(int=10_004),
        run_id=RUN_ID,
        sequence=2,
        created_at=NOW,
        payload=ApprovalRequestedPayload(
            approval_request_id=UUID(int=10_005),
            tool_call_id=UUID(int=10_006),
            tool_name="apply_patch",
            arguments_digest="a" * 64,
            arguments_preview={
                "changed_paths": ["src/value.py"],
                "patch_bytes": 120,
                "paths_truncated": False,
            },
            reason="r" * 700,
        ),
    )

    projected = event_response(event)
    dumped = projected.model_dump_json()

    assert len(projected.payload["reason"]) <= 500
    assert projected.payload["arguments_preview"]["changed_paths"] == ["src/value.py"]
    assert "unified_diff" not in dumped
