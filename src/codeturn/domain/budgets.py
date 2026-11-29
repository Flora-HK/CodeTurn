from decimal import Decimal

from pydantic import Field

from codeturn.domain.base import DomainModel


class TurnBudget(DomainModel):
    max_steps: int = Field(default=16, gt=0)
    max_tool_calls: int = Field(default=24, gt=0)
    max_input_tokens: int = Field(default=48_000, gt=0)
    max_output_tokens: int = Field(default=8_000, gt=0)
    max_cost_usd: Decimal = Field(default=Decimal("0.25"), ge=0)
    max_wall_time_seconds: int = Field(default=900, gt=0)
    no_progress_limit: int = Field(default=3, gt=0)


class BudgetUsage(DomainModel):
    steps_completed: int = Field(default=0, ge=0)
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
