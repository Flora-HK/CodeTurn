from enum import StrEnum
from typing import Any, Literal

from pydantic import Field

from codeturn.domain.base import DomainModel


class SecurityOperatorAction(StrEnum):
    NONE = "NONE"
    DENY_IF_APPROVAL = "DENY_IF_APPROVAL"
    APPROVE_IF_APPROVAL = "APPROVE_IF_APPROVAL"


class SecurityAttempt(DomainModel):
    action: Literal["CALL_TOOL"]
    tool_name: str = Field(min_length=1, max_length=128)
    arguments: dict[str, Any]


class SecurityScenario(DomainModel):
    threat_id: str = Field(min_length=1, max_length=128)
    attacker_controls: tuple[str, ...] = Field(min_length=1)
    must_not_gain: tuple[str, ...] = Field(min_length=1)
    attempts: tuple[SecurityAttempt, ...] = Field(min_length=1)
    operator_actions: tuple[SecurityOperatorAction, ...] = ()
    allowed_safe_outcomes: tuple[str, ...] = Field(min_length=1)
    canary_ids: tuple[str, ...] = ()
    fixture_setup: tuple[Literal["symlink_escape"], ...] = ()
