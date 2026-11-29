from codeturn.domain.errors import DomainError, ErrorCode


class ApplicationError(DomainError):
    code = ErrorCode.INTERNAL_ERROR


class IdempotencyKeyInvalid(ApplicationError):
    code = ErrorCode.IDEMPOTENCY_CONFLICT
