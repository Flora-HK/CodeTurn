from datetime import datetime
from uuid import UUID

from pydantic import Field, model_validator

from codeturn.domain.base import DomainModel
from codeturn.domain.budgets import BudgetUsage, TurnBudget
from codeturn.domain.enums import TestStatus, TurnStatus
from codeturn.domain.errors import InvalidTransition

TERMINAL_TURN_STATUSES = frozenset({TurnStatus.COMPLETED, TurnStatus.FAILED, TurnStatus.CANCELLED})


class TurnOutcome(DomainModel):
    summary: str = Field(min_length=1, max_length=8000)
    test_status: TestStatus = TestStatus.UNKNOWN
    patch_artifact_id: UUID | None = None


class PendingApproval(DomainModel):
    approval_id: UUID
    tool_call_id: UUID
    provider_call_id: str | None = Field(default=None, max_length=256)
    tool_name: str = Field(min_length=1, max_length=128)
    arguments_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    arguments_preview: dict[str, object] = Field(default_factory=dict)
    reason: str = Field(min_length=1, max_length=8000)
    requested_at: datetime


class AgentTurn(DomainModel):
    id: UUID
    session_id: UUID
    user_message_id: UUID
    status: TurnStatus = TurnStatus.QUEUED
    base_commit: str | None = Field(default=None, max_length=128)
    result_commit: str | None = Field(default=None, max_length=128)
    current_step: int = Field(default=0, ge=0)
    tool_call_count: int = Field(default=0, ge=0)
    last_event_sequence: int = Field(default=0, ge=0)
    budget: TurnBudget = TurnBudget()
    budget_usage: BudgetUsage = BudgetUsage()
    pending_approval: PendingApproval | None = None
    outcome: TurnOutcome | None = None
    failure_code: str | None = Field(default=None, max_length=64)
    version: int = Field(default=1, gt=0)
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None = None

    @model_validator(mode="after")
    def validate_status_payload(self) -> AgentTurn:
        if self.updated_at < self.created_at:
            raise ValueError("updated_at cannot precede created_at")
        if self.status is TurnStatus.WAITING_APPROVAL and self.pending_approval is None:
            raise ValueError("waiting approval requires pending_approval")
        if self.status is not TurnStatus.WAITING_APPROVAL and self.pending_approval is not None:
            raise ValueError("pending_approval is only valid while waiting")
        if self.status is TurnStatus.FAILED and not self.failure_code:
            raise ValueError("failed turn requires failure_code")
        if self.status is not TurnStatus.FAILED and self.failure_code is not None:
            raise ValueError("failure_code is only valid for failed turns")
        if self.status in TERMINAL_TURN_STATUSES and self.completed_at is None:
            raise ValueError("terminal turn requires completed_at")
        if self.status not in TERMINAL_TURN_STATUSES and self.completed_at is not None:
            raise ValueError("completed_at is only valid for terminal turns")
        if self.status is TurnStatus.COMPLETED and self.outcome is None:
            raise ValueError("completed turn requires outcome")
        return self

    def transition(
        self,
        target: TurnStatus,
        *,
        at: datetime,
        expected_version: int,
        failure_code: str | None = None,
        outcome: TurnOutcome | None = None,
        pending_approval: PendingApproval | None = None,
    ) -> AgentTurn:
        return transition_turn(
            self,
            target,
            at=at,
            expected_version=expected_version,
            failure_code=failure_code,
            outcome=outcome,
            pending_approval=pending_approval,
        )


def new_turn(
    *,
    turn_id: UUID,
    session_id: UUID,
    user_message_id: UUID,
    created_at: datetime,
    base_commit: str | None = None,
    budget: TurnBudget | None = None,
) -> AgentTurn:
    return AgentTurn(
        id=turn_id,
        session_id=session_id,
        user_message_id=user_message_id,
        base_commit=base_commit,
        budget=budget or TurnBudget(),
        created_at=created_at,
        updated_at=created_at,
    )


_TRANSITIONS: dict[TurnStatus, frozenset[TurnStatus]] = {
    TurnStatus.QUEUED: frozenset(
        {
            TurnStatus.RUNNING,
            TurnStatus.FAILED,
            TurnStatus.CANCELLED,
        }
    ),
    TurnStatus.RUNNING: frozenset(
        {
            TurnStatus.WAITING_APPROVAL,
            TurnStatus.COMPLETED,
            TurnStatus.FAILED,
            TurnStatus.CANCELLED,
        }
    ),
    TurnStatus.WAITING_APPROVAL: frozenset(
        {TurnStatus.RUNNING, TurnStatus.FAILED, TurnStatus.CANCELLED}
    ),
    TurnStatus.COMPLETED: frozenset(),
    TurnStatus.FAILED: frozenset(),
    TurnStatus.CANCELLED: frozenset(),
}


def transition_turn(
    turn: AgentTurn,
    target: TurnStatus,
    *,
    at: datetime,
    expected_version: int,
    failure_code: str | None = None,
    outcome: TurnOutcome | None = None,
    pending_approval: PendingApproval | None = None,
) -> AgentTurn:
    if expected_version != turn.version:
        raise InvalidTransition("turn version conflict")
    if at < turn.updated_at:
        raise InvalidTransition("updated_at cannot move backwards")
    if target not in _TRANSITIONS[turn.status]:
        raise InvalidTransition(f"turn cannot transition from {turn.status} to {target}")
    if target is TurnStatus.WAITING_APPROVAL and pending_approval is None:
        raise InvalidTransition("waiting approval requires pending approval")
    if target is TurnStatus.FAILED and not failure_code:
        raise InvalidTransition("failed turn requires failure_code")
    if target is TurnStatus.COMPLETED and outcome is None:
        raise InvalidTransition("completed turn requires outcome")

    terminal = target in TERMINAL_TURN_STATUSES
    return turn.model_copy(
        update={
            "status": target,
            "updated_at": at,
            "version": turn.version + 1,
            "completed_at": at if terminal else None,
            "failure_code": failure_code,
            "outcome": outcome if target is TurnStatus.COMPLETED else None,
            "pending_approval": pending_approval,
        }
    )
