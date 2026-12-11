from enum import StrEnum

from pydantic import Field

from codeturn.domain.base import DomainModel


class ContextSelectionReason(StrEnum):
    PROTECTED = "PROTECTED"
    RELEVANCE = "RELEVANCE"
    RECENCY = "RECENCY"


class ContextOmissionReason(StrEnum):
    BUDGET = "BUDGET"
    MESSAGE_LIMIT = "MESSAGE_LIMIT"


class ContextSelection(DomainModel):
    sequence: int = Field(ge=0)
    reason: ContextSelectionReason


class ContextOmission(DomainModel):
    sequence: int = Field(ge=0)
    reason: ContextOmissionReason


class ContextPlan(DomainModel):
    selected: tuple[ContextSelection, ...]
    omitted: tuple[ContextOmission, ...]
    estimated_tokens: int = Field(ge=0)
    token_budget: int = Field(gt=0)
