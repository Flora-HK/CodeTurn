from enum import StrEnum


class ErrorCode(StrEnum):
    SESSION_NOT_FOUND = "SESSION_NOT_FOUND"
    TURN_NOT_FOUND = "TURN_NOT_FOUND"
    SESSION_ARCHIVED = "SESSION_ARCHIVED"
    SESSION_VERSION_CONFLICT = "SESSION_VERSION_CONFLICT"
    TURN_VERSION_CONFLICT = "TURN_VERSION_CONFLICT"
    INVALID_TRANSITION = "INVALID_TRANSITION"
    IDEMPOTENCY_CONFLICT = "IDEMPOTENCY_CONFLICT"
    ACTION_INVALID = "ACTION_INVALID"
    MODEL_ERROR = "MODEL_ERROR"
    MODEL_TIMEOUT = "MODEL_TIMEOUT"
    TOOL_NOT_FOUND = "TOOL_NOT_FOUND"
    TOOL_ARGUMENT_INVALID = "TOOL_ARGUMENT_INVALID"
    TOOL_DENIED = "TOOL_DENIED"
    TOOL_TIMEOUT = "TOOL_TIMEOUT"
    TOOL_EXECUTION_FAILED = "TOOL_EXECUTION_FAILED"
    TOOL_RESULT_UNCERTAIN = "TOOL_RESULT_UNCERTAIN"
    WORKSPACE_ESCAPE = "WORKSPACE_ESCAPE"
    WORKSPACE_UNAVAILABLE = "WORKSPACE_UNAVAILABLE"
    SANDBOX_UNAVAILABLE = "SANDBOX_UNAVAILABLE"
    BUDGET_EXHAUSTED = "BUDGET_EXHAUSTED"
    CONTEXT_COMPACTION_FAILED = "CONTEXT_COMPACTION_FAILED"
    APPROVAL_NOT_PENDING = "APPROVAL_NOT_PENDING"
    CHECKPOINT_INVALID = "CHECKPOINT_INVALID"
    INTERNAL_ERROR = "INTERNAL_ERROR"


class DomainError(RuntimeError):
    code: ErrorCode

    def __init__(self, message: str, *, code: ErrorCode | None = None) -> None:
        self.code = code or self.code
        super().__init__(message)


class InvalidTransition(DomainError):
    code = ErrorCode.INVALID_TRANSITION


class DomainValidationError(DomainError):
    code = ErrorCode.INTERNAL_ERROR


class SessionNotFound(DomainError):
    code = ErrorCode.SESSION_NOT_FOUND


class TurnNotFound(DomainError):
    code = ErrorCode.TURN_NOT_FOUND


class VersionConflict(DomainError):
    code = ErrorCode.SESSION_VERSION_CONFLICT


class WorkspaceEscape(DomainError):
    code = ErrorCode.WORKSPACE_ESCAPE


class WorkspaceUnavailable(DomainError):
    code = ErrorCode.WORKSPACE_UNAVAILABLE
