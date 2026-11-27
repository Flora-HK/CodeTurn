from decimal import Decimal

import pytest
from pydantic import ValidationError

from repairpilot.domain.budgets import (
    BudgetDelta,
    BudgetUsage,
    RunBudget,
    add_budget_usage,
    consume_budget,
    ensure_budget_available,
)
from repairpilot.domain.errors import BudgetExhausted, ErrorCode


def make_budget(*, max_steps: int = 10, max_tool_calls: int = 10) -> RunBudget:
    return RunBudget(
        max_steps=max_steps,
        max_tool_calls=max_tool_calls,
        max_input_tokens=1_000,
        max_output_tokens=500,
        max_cost_usd=Decimal("1.00"),
        max_wall_time_seconds=600,
        no_progress_limit=3,
    )


def test_budget_usage_can_increase_within_limits() -> None:
    usage = consume_budget(
        make_budget(),
        BudgetUsage(),
        BudgetDelta(steps=1, tool_calls=2, input_tokens=100),
    )
    assert usage.steps_completed == 1
    assert usage.tool_calls_completed == 2
    assert usage.input_tokens == 100


def test_reaching_hard_budget_raises_stable_error() -> None:
    with pytest.raises(BudgetExhausted) as caught:
        consume_budget(
            make_budget(max_steps=1),
            BudgetUsage(),
            BudgetDelta(steps=1),
        )
    assert caught.value.code is ErrorCode.BUDGET_EXHAUSTED


def test_negative_budget_delta_is_rejected() -> None:
    with pytest.raises(ValidationError):
        BudgetDelta(tool_calls=-1)


def test_budget_helpers_separate_accumulation_from_checking() -> None:
    updated = add_budget_usage(
        BudgetUsage(),
        BudgetDelta(output_tokens=500),
    )
    assert updated.output_tokens == 500

    with pytest.raises(BudgetExhausted):
        ensure_budget_available(make_budget(), updated)
