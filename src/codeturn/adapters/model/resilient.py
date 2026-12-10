import asyncio
import logging
import random
import time
from collections import Counter, deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from decimal import Decimal
from math import ceil, floor

from codeturn.domain.model import (
    ModelRequest,
    ModelResponse,
    ProviderCapabilities,
    ToolCallBlock,
)
from codeturn.ports.model_provider import (
    ModelFailureKind,
    ModelProvider,
    ModelProviderError,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class RetryPolicy:
    max_attempts: int = 3
    initial_backoff_seconds: float = 0.25
    max_backoff_seconds: float = 4.0
    jitter_ratio: float = 0.2

    def __post_init__(self) -> None:
        if self.max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        if self.initial_backoff_seconds < 0 or self.max_backoff_seconds < 0:
            raise ValueError("backoff seconds must be non-negative")
        if not 0 <= self.jitter_ratio <= 1:
            raise ValueError("jitter_ratio must be between 0 and 1")


@dataclass(frozen=True, slots=True)
class ModelMetricsSnapshot:
    requests: int
    provider_attempts: int
    successes: int
    failures: int
    retries: int
    fallback_attempts: int
    fallback_successes: int
    fallback_failures: int
    input_tokens: int
    output_tokens: int
    cost_usd: Decimal
    p50_latency_ms: float | None
    p95_latency_ms: float | None
    failures_by_kind: dict[ModelFailureKind, int]


class ModelReliabilityMetrics:
    def __init__(self, *, latency_capacity: int = 2048) -> None:
        self._requests = 0
        self._provider_attempts = 0
        self._successes = 0
        self._failures = 0
        self._retries = 0
        self._fallback_attempts = 0
        self._fallback_successes = 0
        self._fallback_failures = 0
        self._input_tokens = 0
        self._output_tokens = 0
        self._cost_usd = Decimal("0")
        self._latencies_ms: deque[float] = deque(maxlen=latency_capacity)
        self._failures_by_kind: Counter[ModelFailureKind] = Counter()

    def begin_request(self) -> None:
        self._requests += 1

    def record_attempt(
        self,
        *,
        latency_ms: float,
        response: ModelResponse | None = None,
        error_kind: ModelFailureKind | None = None,
    ) -> None:
        self._provider_attempts += 1
        self._latencies_ms.append(max(latency_ms, 0))
        if response is not None:
            self._successes += 1
            self._input_tokens += response.input_tokens
            self._output_tokens += response.output_tokens
            self._cost_usd += response.cost_usd or Decimal("0")
            return
        self._failures += 1
        self._failures_by_kind[error_kind or ModelFailureKind.UNKNOWN] += 1

    def record_retry(self) -> None:
        self._retries += 1

    def record_fallback_attempt(self) -> None:
        self._fallback_attempts += 1

    def record_fallback_success(self) -> None:
        self._fallback_successes += 1

    def record_fallback_failure(self) -> None:
        self._fallback_failures += 1

    def snapshot(self) -> ModelMetricsSnapshot:
        latencies = sorted(self._latencies_ms)
        return ModelMetricsSnapshot(
            requests=self._requests,
            provider_attempts=self._provider_attempts,
            successes=self._successes,
            failures=self._failures,
            retries=self._retries,
            fallback_attempts=self._fallback_attempts,
            fallback_successes=self._fallback_successes,
            fallback_failures=self._fallback_failures,
            input_tokens=self._input_tokens,
            output_tokens=self._output_tokens,
            cost_usd=self._cost_usd,
            p50_latency_ms=_percentile(latencies, 0.50),
            p95_latency_ms=_percentile(latencies, 0.95),
            failures_by_kind=dict(self._failures_by_kind),
        )


class ReliableModelProvider:
    def __init__(
        self,
        primary: ModelProvider,
        *,
        policy: RetryPolicy | None = None,
        fallback: ModelProvider | None = None,
        metrics: ModelReliabilityMetrics | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        clock: Callable[[], float] = time.perf_counter,
        random_value: Callable[[], float] = random.random,
    ) -> None:
        self._primary = primary
        self._policy = policy or RetryPolicy()
        self._fallback = fallback
        self.metrics = metrics or ModelReliabilityMetrics()
        self._sleep = sleep
        self._clock = clock
        self._random_value = random_value
        self.name = primary.name
        self.model = primary.model
        capabilities = getattr(primary, "capabilities", None)
        self.capabilities = (
            capabilities
            if isinstance(capabilities, ProviderCapabilities)
            else ProviderCapabilities()
        )

    async def decide(self, request: ModelRequest) -> ModelResponse:
        self.metrics.begin_request()
        for attempt in range(1, self._policy.max_attempts + 1):
            try:
                return await self._attempt(self._primary, request, attempt=attempt)
            except ModelProviderError as error:
                if attempt < self._policy.max_attempts and error.retryable:
                    self.metrics.record_retry()
                    await self._sleep(self._backoff(attempt - 1))
                    continue
                if error.fallback_eligible and self._fallback is not None:
                    return await self._use_fallback(request, error)
                raise
        raise AssertionError("retry loop exited unexpectedly")

    async def _attempt(
        self,
        provider: ModelProvider,
        request: ModelRequest,
        *,
        attempt: int,
    ) -> ModelResponse:
        started = self._clock()
        try:
            response = await provider.decide(request)
            _validate_response(response)
        except ModelProviderError as error:
            self.metrics.record_attempt(
                latency_ms=_elapsed_ms(started, self._clock()),
                error_kind=error.kind,
            )
            logger.warning(
                "model provider attempt failed",
                extra={
                    "provider": provider.name,
                    "model": provider.model,
                    "attempt": attempt,
                    "failure_kind": error.kind.value,
                    "status_code": error.status_code,
                },
            )
            raise
        except Exception:
            self.metrics.record_attempt(
                latency_ms=_elapsed_ms(started, self._clock()),
                error_kind=ModelFailureKind.UNKNOWN,
            )
            raise
        self.metrics.record_attempt(
            latency_ms=_elapsed_ms(started, self._clock()),
            response=response,
        )
        return response

    async def _use_fallback(
        self,
        request: ModelRequest,
        primary_error: ModelProviderError,
    ) -> ModelResponse:
        assert self._fallback is not None
        self.metrics.record_fallback_attempt()
        try:
            response = await self._attempt(self._fallback, request, attempt=1)
        except Exception as error:
            self.metrics.record_fallback_failure()
            raise ModelProviderError(
                ModelFailureKind.FALLBACK_FAILED,
                retryable=False,
                fallback_eligible=False,
            ) from error
        self.metrics.record_fallback_success()
        logger.warning(
            "model provider fallback succeeded",
            extra={
                "primary_provider": self._primary.name,
                "primary_failure_kind": primary_error.kind.value,
                "fallback_provider": self._fallback.name,
            },
        )
        return response.model_copy(
            update={
                "primary_failure_kind": primary_error.kind.value,
                "primary_status_code": primary_error.status_code,
            }
        )

    def _backoff(self, retry_index: int) -> float:
        delay = min(
            self._policy.initial_backoff_seconds * (2**retry_index),
            self._policy.max_backoff_seconds,
        )
        if self._policy.jitter_ratio == 0:
            return delay
        jitter = (self._random_value() * 2) - 1
        return max(delay * (1 + (jitter * self._policy.jitter_ratio)), 0)


def _validate_response(response: ModelResponse) -> None:
    if not response.blocks:
        raise ModelProviderError(ModelFailureKind.INVALID_RESPONSE)
    provider_call_ids = [
        block.provider_call_id
        for block in response.blocks
        if isinstance(block, ToolCallBlock)
    ]
    if len(provider_call_ids) != len(set(provider_call_ids)):
        raise ModelProviderError(ModelFailureKind.INVALID_RESPONSE)


def _elapsed_ms(started: float, finished: float) -> float:
    return max((finished - started) * 1_000, 0)


def _percentile(values: list[float], percentile: float) -> float | None:
    if not values:
        return None
    rank = (len(values) - 1) * percentile
    lower = floor(rank)
    upper = ceil(rank)
    if lower == upper:
        return values[lower]
    weight = rank - lower
    return values[lower] + ((values[upper] - values[lower]) * weight)
