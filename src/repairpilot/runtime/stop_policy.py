from dataclasses import dataclass
from datetime import datetime

from repairpilot.domain.budgets import BudgetUsage
from repairpilot.domain.errors import ErrorCode
from repairpilot.domain.run import AgentRun


@dataclass(frozen=True, slots=True)
class LoopStop:
    error_code: ErrorCode
    reason: str


class StopPolicy:
    def check(
        self,
        *,
        run: AgentRun,
        usage: BudgetUsage,
        now: datetime,
        started_at: datetime,
        checking_tool: bool = False,
    ) -> LoopStop | None:
        if usage.steps_completed >= run.budget.max_steps:
            return LoopStop(ErrorCode.BUDGET_EXHAUSTED, "max_steps reached")
        if checking_tool and usage.tool_calls_completed >= run.budget.max_tool_calls:
            return LoopStop(ErrorCode.BUDGET_EXHAUSTED, "max_tool_calls reached")
        if usage.input_tokens >= run.budget.max_input_tokens:
            return LoopStop(ErrorCode.BUDGET_EXHAUSTED, "max_input_tokens reached")
        if usage.output_tokens >= run.budget.max_output_tokens:
            return LoopStop(ErrorCode.BUDGET_EXHAUSTED, "max_output_tokens reached")
        if usage.cost_usd >= run.budget.max_cost_usd:
            return LoopStop(ErrorCode.BUDGET_EXHAUSTED, "max_cost_usd reached")

        elapsed = max(0, int((now - started_at).total_seconds()))
        if elapsed >= run.budget.max_wall_time_seconds:
            return LoopStop(ErrorCode.BUDGET_EXHAUSTED, "max_wall_time_seconds reached")
        if run.no_progress_streak >= run.budget.no_progress_limit:
            return LoopStop(ErrorCode.NO_PROGRESS, "no_progress_limit reached")
        return None
