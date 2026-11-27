from enum import StrEnum
from typing import ClassVar


class ErrorCode(StrEnum):
    DOMAIN_VALIDATION_ERROR = "DOMAIN_VALIDATION_ERROR"
    INVALID_TRANSITION = "INVALID_TRANSITION"
    BUDGET_EXHAUSTED = "BUDGET_EXHAUSTED"
    CHECKPOINT_INVALID = "CHECKPOINT_INVALID"
    EVENT_SEQUENCE_CONFLICT = "EVENT_SEQUENCE_CONFLICT"
    WORKSPACE_ESCAPE = "WORKSPACE_ESCAPE"


class DomainError(Exception):
    code: ClassVar[ErrorCode] = ErrorCode.DOMAIN_VALIDATION_ERROR

    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__(message)


class DomainValidationError(DomainError):
    pass


class InvalidTransition(DomainError):
    code = ErrorCode.INVALID_TRANSITION


class BudgetExhausted(DomainError):
    code = ErrorCode.BUDGET_EXHAUSTED


class CheckpointInvalid(DomainError):
    code = ErrorCode.CHECKPOINT_INVALID


class EventSequenceConflict(DomainError):
    code = ErrorCode.EVENT_SEQUENCE_CONFLICT


class WorkspaceEscape(DomainError):
    code = ErrorCode.WORKSPACE_ESCAPE
