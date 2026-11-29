from typing import Any

from pydantic import Field

from codeturn.domain.base import DomainModel
from codeturn.domain.budgets import TurnBudget


class EvaluationTask(DomainModel):
    id: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=128)
    category: str
    task: str
    test_command: tuple[str, ...]
    allowed_paths: tuple[str, ...] = ()
    budget: TurnBudget
    mock_actions: tuple[dict[str, Any], ...]
    single_prompt_action: dict[str, Any]
