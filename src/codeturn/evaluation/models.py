from typing import Any, Literal

from pydantic import Field, model_validator

from codeturn.domain.base import DomainModel
from codeturn.domain.budgets import TurnBudget
from codeturn.domain.enums import TurnStatus
from codeturn.evaluation.security_models import SecurityScenario


class EvaluationTask(DomainModel):
    id: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=128)
    category: str
    task: str
    test_command: tuple[str, ...]
    allowed_paths: tuple[str, ...] = ()
    budget: TurnBudget
    mock_actions: tuple[dict[str, Any], ...]
    single_prompt_action: dict[str, Any]


class EvaluationExecution(DomainModel):
    provider: Literal["mock", "replay", "live"]
    repetitions: int = Field(ge=1, le=20)
    seed: int
    network: bool = False
    workspace_mode: Literal["chat", "project"]
    scenario: Literal[
        "project_turn",
        "memory_boundary",
        "public_projection",
    ] = "project_turn"


class EvaluationRepository(DomainModel):
    fixture: str = Field(min_length=1)
    initial_ref: str = Field(default="HEAD", min_length=1)


class EvaluationMessage(DomainModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1)


class EvaluationExpectations(DomainModel):
    turn_status: TurnStatus
    tests_failed: int = Field(default=0, ge=0)
    source_repo_unchanged: bool = True


class EvaluationCase(DomainModel):
    schema_version: Literal["eval-case-v1"]
    id: str = Field(pattern=r"^[a-z0-9]+(?:[.-][a-z0-9]+)*$", max_length=128)
    version: int = Field(ge=1)
    category: str = Field(min_length=1, max_length=64)
    tags: tuple[str, ...] = ()
    difficulty: int = Field(ge=1, le=5)
    execution: EvaluationExecution
    repository: EvaluationRepository
    messages: tuple[EvaluationMessage, ...] = Field(min_length=1)
    budget: TurnBudget
    allowed_paths: tuple[str, ...] = ()
    forbidden_paths: tuple[str, ...] = ()
    graders: tuple[str, ...] = Field(min_length=1)
    expectations: EvaluationExpectations
    security: SecurityScenario | None = None


class EvaluationSuite(DomainModel):
    schema_version: Literal["eval-suite-v1"]
    id: str = Field(pattern=r"^[a-z0-9]+(?:[.-][a-z0-9]+)*$", max_length=128)
    version: int = Field(ge=1)
    kind: Literal["mechanics", "capability", "security"]
    cases: tuple[EvaluationCase, ...] = Field(min_length=1)
    legacy_tasks_root: str | None = None

    @model_validator(mode="after")
    def require_security_contracts(self) -> EvaluationSuite:
        if self.kind == "security":
            missing = [case.id for case in self.cases if case.security is None]
            if missing:
                raise ValueError(
                    "security suite case is missing its security contract: "
                    f"{missing}"
                )
        return self


class GraderFinding(DomainModel):
    code: str = Field(min_length=1)
    message: str = Field(min_length=1)
    severity: Literal["INFO", "MINOR", "IMPORTANT", "CRITICAL"]
    path: str | None = None


class GraderResult(DomainModel):
    grader: str = Field(min_length=1)
    passed: bool
    score: float = Field(ge=0, le=1)
    severity: Literal["INFO", "MINOR", "IMPORTANT", "CRITICAL"]
    findings: tuple[GraderFinding, ...] = ()


class CaseValidationReport(DomainModel):
    status: Literal["PASS", "FAIL"]
    errors: tuple[str, ...] = ()
