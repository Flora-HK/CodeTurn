from decimal import Decimal

from pydantic import Field

from repairpilot.domain.base import DomainModel
from repairpilot.domain.errors import BudgetExhausted


class RunBudget(DomainModel):
    max_steps: int = Field(gt=0)
    max_tool_calls: int = Field(gt=0)
    max_input_tokens: int = Field(gt=0)
    max_output_tokens: int = Field(gt=0)
    max_cost_usd: Decimal = Field(ge=0)
    max_wall_time_seconds: int = Field(gt=0)
    no_progress_limit: int = Field(gt=0)


class BudgetUsage(DomainModel):
    steps_completed: int = Field(default=0, ge=0)
    tool_calls_completed: int = Field(default=0, ge=0)
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    cost_usd: Decimal = Field(default=Decimal("0"), ge=0)
    elapsed_seconds: int = Field(default=0, ge=0)


class BudgetDelta(DomainModel):
    steps: int = Field(default=0, ge=0)
    tool_calls: int = Field(default=0, ge=0)
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    cost_usd: Decimal = Field(default=Decimal("0"), ge=0)
    elapsed_seconds: int = Field(default=0, ge=0)


def add_budget_usage(usage: BudgetUsage, delta: BudgetDelta) -> BudgetUsage:
    return BudgetUsage(
        steps_completed=usage.steps_completed + delta.steps,
        tool_calls_completed=usage.tool_calls_completed + delta.tool_calls,
        input_tokens=usage.input_tokens + delta.input_tokens,
        output_tokens=usage.output_tokens + delta.output_tokens,
        cost_usd=usage.cost_usd + delta.cost_usd,
        elapsed_seconds=usage.elapsed_seconds + delta.elapsed_seconds,
    )


def ensure_budget_available(budget: RunBudget, usage: BudgetUsage) -> None:
    limits = (
        (usage.steps_completed, budget.max_steps, "max_steps"),
        (usage.tool_calls_completed, budget.max_tool_calls, "max_tool_calls"),
        (usage.input_tokens, budget.max_input_tokens, "max_input_tokens"),
        (usage.output_tokens, budget.max_output_tokens, "max_output_tokens"),
        (usage.cost_usd, budget.max_cost_usd, "max_cost_usd"),
        (usage.elapsed_seconds, budget.max_wall_time_seconds, "max_wall_time_seconds"),
    )
    for current, limit, name in limits:
        if current >= limit:
            raise BudgetExhausted(f"{name} reached")


def consume_budget(
    budget: RunBudget,
    usage: BudgetUsage,
    delta: BudgetDelta,
) -> BudgetUsage:
    updated = add_budget_usage(usage, delta)
    ensure_budget_available(budget, updated)
    return updated
