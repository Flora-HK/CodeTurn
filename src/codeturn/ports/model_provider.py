from enum import StrEnum
from typing import Protocol, runtime_checkable

from codeturn.domain.model import ModelRequest, ModelResponse, ProviderCapabilities


class ModelFailureKind(StrEnum):
    RATE_LIMIT = "rate_limit"
    TIMEOUT = "timeout"
    CONNECTION = "connection"
    SERVER_ERROR = "server_error"
    INVALID_RESPONSE = "invalid_response"
    AUTHENTICATION = "authentication"
    CLIENT_ERROR = "client_error"
    CONTEXT_OVERFLOW = "context_overflow"
    FALLBACK_FAILED = "fallback_failed"
    UNKNOWN = "unknown"


class ModelProviderError(RuntimeError):
    def __init__(
        self,
        kind: ModelFailureKind,
        *,
        retryable: bool | None = None,
        fallback_eligible: bool | None = None,
        status_code: int | None = None,
    ) -> None:
        retryable_kinds = {
            ModelFailureKind.RATE_LIMIT,
            ModelFailureKind.TIMEOUT,
            ModelFailureKind.CONNECTION,
            ModelFailureKind.SERVER_ERROR,
            ModelFailureKind.INVALID_RESPONSE,
        }
        self.kind = kind
        self.retryable = kind in retryable_kinds if retryable is None else retryable
        self.fallback_eligible = (
            self.retryable if fallback_eligible is None else fallback_eligible
        )
        self.status_code = status_code
        super().__init__(f"model provider failure: {kind.value}")


@runtime_checkable
class ModelProvider(Protocol):
    name: str
    model: str
    capabilities: ProviderCapabilities

    async def decide(self, request: ModelRequest) -> ModelResponse: ...
