from enum import StrEnum
from typing import ClassVar


class ErrorCode(StrEnum):
    DOMAIN_VALIDATION_ERROR = "DOMAIN_VALIDATION_ERROR"
    INVALID_TRANSITION = "INVALID_TRANSITION"
    BUDGET_EXHAUSTED = "BUDGET_EXHAUSTED"
    CHECKPOINT_INVALID = "CHECKPOINT_INVALID"
    EVENT_SEQUENCE_CONFLICT = "EVENT_SEQUENCE_CONFLICT"
    WORKSPACE_ESCAPE = "WORKSPACE_ESCAPE"
    WORKSPACE_UNAVAILABLE = "WORKSPACE_UNAVAILABLE"
    SANDBOX_UNAVAILABLE = "SANDBOX_UNAVAILABLE"
    TOOL_TIMEOUT = "TOOL_TIMEOUT"
    CONTEXT_COMPACTION_FAILED = "CONTEXT_COMPACTION_FAILED"
    RUN_VERSION_CONFLICT = "RUN_VERSION_CONFLICT"
    RUN_LEASE_CONFLICT = "RUN_LEASE_CONFLICT"
    RUN_NOT_RESUMABLE = "RUN_NOT_RESUMABLE"
    DATABASE_UNAVAILABLE = "DATABASE_UNAVAILABLE"
    ACTION_INVALID = "ACTION_INVALID"
    MODEL_ERROR = "MODEL_ERROR"
    TOOL_EXECUTION_FAILED = "TOOL_EXECUTION_FAILED"
    TOOL_NOT_FOUND = "TOOL_NOT_FOUND"
    TOOL_ARGUMENT_INVALID = "TOOL_ARGUMENT_INVALID"
    TOOL_DENIED = "TOOL_DENIED"
    NO_PROGRESS = "NO_PROGRESS"
    COMPLETION_UNVERIFIED = "COMPLETION_UNVERIFIED"
    INTERNAL_ERROR = "INTERNAL_ERROR"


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


class WorkspaceUnavailable(DomainError):
    code = ErrorCode.WORKSPACE_UNAVAILABLE


class SandboxUnavailable(DomainError):
    code = ErrorCode.SANDBOX_UNAVAILABLE


class ToolTimeout(DomainError):
    code = ErrorCode.TOOL_TIMEOUT


class ToolDenied(DomainError):
    code = ErrorCode.TOOL_DENIED


class RunVersionConflict(DomainError):
    code = ErrorCode.RUN_VERSION_CONFLICT


class RunLeaseConflict(DomainError):
    code = ErrorCode.RUN_LEASE_CONFLICT


class RunNotResumable(DomainError):
    code = ErrorCode.RUN_NOT_RESUMABLE


class DatabaseUnavailable(DomainError):
    code = ErrorCode.DATABASE_UNAVAILABLE
