from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from repairpilot.domain.budgets import RunBudget
from repairpilot.domain.enums import WorkspaceKind, WorkspaceState
from repairpilot.domain.run import AgentRun, RunSpec, new_run
from repairpilot.domain.workspace import WorkspaceRef

NOW = datetime(2026, 11, 27, 12, tzinfo=UTC)
RUN_ID = UUID("00000000-0000-4000-8000-000000000100")


def make_run(
    *,
    max_steps: int = 4,
    max_tool_calls: int = 4,
    max_input_tokens: int = 10_000,
    max_output_tokens: int = 2_000,
    max_cost_usd: Decimal = Decimal("1.00"),
    max_wall_time_seconds: int = 3_600,
    no_progress_limit: int = 2,
) -> AgentRun:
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
            max_steps=max_steps,
            max_tool_calls=max_tool_calls,
            max_input_tokens=max_input_tokens,
            max_output_tokens=max_output_tokens,
            max_cost_usd=max_cost_usd,
            max_wall_time_seconds=max_wall_time_seconds,
            no_progress_limit=no_progress_limit,
        ),
        workspace_ref=WorkspaceRef(
            workspace_id=UUID("00000000-0000-4000-8000-000000000101"),
            kind=WorkspaceKind.DOCKER,
            state=WorkspaceState.READY,
            base_commit="abc123",
            created_at=NOW,
        ),
        created_at=NOW,
    )
