from datetime import timedelta

from repairpilot.domain.budgets import BudgetUsage
from repairpilot.domain.errors import ErrorCode
from repairpilot.runtime.stop_policy import StopPolicy
from tests.support.factories import NOW, make_run


def test_step_limit_stops_next_iteration() -> None:
    run = make_run(max_steps=1)
    stop = StopPolicy().check(
        run=run,
        usage=BudgetUsage(steps_completed=1),
        now=NOW,
        started_at=NOW,
    )
    assert stop is not None
    assert stop.error_code is ErrorCode.BUDGET_EXHAUSTED


def test_tool_call_limit_is_checked_before_tool() -> None:
    run = make_run(max_tool_calls=1)
    stop = StopPolicy().check(
        run=run,
        usage=BudgetUsage(tool_calls_completed=1),
        now=NOW,
        started_at=NOW,
        checking_tool=True,
    )
    assert stop is not None
    assert stop.error_code is ErrorCode.BUDGET_EXHAUSTED


def test_no_progress_limit_has_stable_code() -> None:
    run = make_run(no_progress_limit=2).model_copy(update={"no_progress_streak": 2})
    stop = StopPolicy().check(
        run=run,
        usage=BudgetUsage(),
        now=NOW,
        started_at=NOW,
    )
    assert stop is not None
    assert stop.error_code is ErrorCode.NO_PROGRESS


def test_wall_time_limit_uses_injected_clock() -> None:
    run = make_run(max_wall_time_seconds=10)
    stop = StopPolicy().check(
        run=run,
        usage=BudgetUsage(),
        now=NOW + timedelta(seconds=10),
        started_at=NOW,
    )
    assert stop is not None
    assert stop.error_code is ErrorCode.BUDGET_EXHAUSTED
