class ApplicationError(Exception):
    code: str


class RunNotFound(ApplicationError):
    code = "RUN_NOT_FOUND"


class ArtifactNotFound(ApplicationError):
    code = "ARTIFACT_NOT_FOUND"


class IdempotencyKeyInvalid(ApplicationError):
    code = "VALIDATION_ERROR"


class IdempotencyKeyConflict(ApplicationError):
    code = "IDEMPOTENCY_KEY_CONFLICT"


class IdempotencyInProgress(ApplicationError):
    code = "IDEMPOTENCY_KEY_CONFLICT"


class ApprovalNotPending(ApplicationError):
    code = "APPROVAL_NOT_PENDING"
