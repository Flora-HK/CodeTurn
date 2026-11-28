from enum import StrEnum
from pathlib import Path

from pydantic import Field, field_validator, model_validator

from repairpilot.domain.actions import AgentAction, FinishAction, ToolCallAction
from repairpilot.domain.base import DomainModel
from repairpilot.domain.budgets import RunBudget


class EvaluationCategory(StrEnum):
    LOGIC = "LOGIC"
    BOUNDARY = "BOUNDARY"
    EXCEPTION = "EXCEPTION"
    API = "API"
    TRANSFORM = "TRANSFORM"
    REFACTOR = "REFACTOR"
    REGRESSION = "REGRESSION"


class EvaluationTask(DomainModel):
    id: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=128)
    category: EvaluationCategory
    task: str = Field(min_length=1, max_length=8_000)
    test_command: tuple[str, ...] = Field(min_length=1, max_length=64)
    allowed_paths: tuple[str, ...] = Field(default=(), max_length=1_000)
    budget: RunBudget
    mock_actions: tuple[AgentAction, ...] = Field(min_length=1, max_length=64)
    single_prompt_action: ToolCallAction

    @field_validator("allowed_paths")
    @classmethod
    def validate_allowed_paths(cls, values: tuple[str, ...]) -> tuple[str, ...]:
        for value in values:
            path = Path(value)
            if path.is_absolute() or ".." in path.parts:
                raise ValueError("allowed_paths must stay inside the repository")
        return values

    @model_validator(mode="after")
    def validate_actions(self) -> EvaluationTask:
        if not isinstance(self.mock_actions[-1], FinishAction):
            raise ValueError("mock_actions must end with FINISH")
        if self.single_prompt_action.tool_name != "apply_patch":
            raise ValueError("single_prompt_action must call apply_patch")
        return self
