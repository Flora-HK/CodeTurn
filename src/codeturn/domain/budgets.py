from decimal import Decimal
from typing import cast

from pydantic import Field, model_validator

from codeturn.domain.base import DomainModel
from codeturn.domain.enums import BudgetKind


class TurnBudget(DomainModel):
    max_steps: int = Field(default=24, gt=0)
    max_tool_calls: int = Field(default=32, gt=0)
    max_total_input_tokens: int = Field(default=250_000, gt=0)
    max_input_tokens: int | None = Field(default=None, gt=0)
    max_output_tokens: int = Field(default=16_000, gt=0)
    max_cost_usd: Decimal = Field(default=Decimal("0.50"), ge=0)
    max_wall_time_seconds: int = Field(default=1_200, gt=0)
    no_progress_limit: int = Field(default=3, gt=0)

    @model_validator(mode="before")
    @classmethod
    def read_legacy_total_input_budget(cls, value: object) -> object:
        if not isinstance(value, dict):
            return value
        data = cast(dict[str, object], value).copy()
        if "max_total_input_tokens" not in data and "max_input_tokens" in data:
            data["max_total_input_tokens"] = data["max_input_tokens"]
        if "max_input_tokens" not in data and "max_total_input_tokens" in data:
            data["max_input_tokens"] = data["max_total_input_tokens"]
        if "max_total_input_tokens" not in data and "max_input_tokens" not in data:
            data["max_total_input_tokens"] = 250_000
            data["max_input_tokens"] = 250_000
        return data

    @model_validator(mode="after")
    def sync_legacy_total_input_budget(self) -> TurnBudget:
        if (
            self.max_input_tokens is not None
            and self.max_input_tokens != self.max_total_input_tokens
        ):
            raise ValueError("max_input_tokens conflicts with max_total_input_tokens")
        return self


class BudgetUsage(DomainModel):
    steps_completed: int = Field(default=0, ge=0)
    tool_calls_started: int = Field(default=0, ge=0)
    tool_calls_completed: int = Field(default=0, ge=0)
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    cost_usd: Decimal = Field(default=Decimal("0"), ge=0)
    elapsed_seconds: int = Field(default=0, ge=0)

    def record_model(self, *, input_tokens: int, output_tokens: int, cost: Decimal) -> BudgetUsage:
        return self.model_copy(
            update={
                "steps_completed": self.steps_completed + 1,
                "input_tokens": self.input_tokens + input_tokens,
                "output_tokens": self.output_tokens + output_tokens,
                "cost_usd": self.cost_usd + cost,
            }
        )


def budget_exhaustion(
    budget: TurnBudget,
    usage: BudgetUsage,
    *,
    next_step_index: int | None = None,
    starting_tool_call: bool = False,
    active_elapsed_seconds: int,
) -> BudgetKind | None:
    if next_step_index is not None and next_step_index > budget.max_steps:
        return BudgetKind.STEPS
    if starting_tool_call and usage.tool_calls_started >= budget.max_tool_calls:
        return BudgetKind.TOOL_CALLS
    if usage.input_tokens >= budget.max_total_input_tokens:
        return BudgetKind.INPUT_TOKENS
    if usage.cost_usd >= budget.max_cost_usd:
        return BudgetKind.COST_USD
    if active_elapsed_seconds >= budget.max_wall_time_seconds:
        return BudgetKind.WALL_TIME
    return None
