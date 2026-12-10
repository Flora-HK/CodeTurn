import asyncio
from collections.abc import Sequence
from decimal import Decimal

import pytest

from codeturn.adapters.model.resilient import (
    ReliableModelProvider,
    RetryPolicy,
)
from codeturn.domain.model import ModelRequest, ModelResponse, ToolCallBlock
from codeturn.ports.model_provider import ModelFailureKind, ModelProviderError

REQUEST = ModelRequest(
    messages=({"role": "user", "content": "Inspect the repository"},),
    max_output_tokens=100,
)


def answer(model: str = "primary") -> ModelResponse:
    return ModelResponse(
        content='{"type":"RESPOND","schema_version":"codeturn-v1","content":"ok"}',
        input_tokens=3,
        output_tokens=2,
        cost_usd=Decimal("0.1"),
        model=model,
    )


class ScriptedProvider:
    name = "scripted"
    model = "scripted-v1"

    def __init__(self, outcomes: Sequence[ModelResponse | Exception]) -> None:
        self._outcomes = list(outcomes)
        self.calls = 0

    async def decide(self, request: ModelRequest) -> ModelResponse:
        _ = request
        self.calls += 1
        outcome = self._outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def failure(kind: ModelFailureKind) -> ModelProviderError:
    retryable = kind in {
        ModelFailureKind.RATE_LIMIT,
        ModelFailureKind.TIMEOUT,
        ModelFailureKind.CONNECTION,
        ModelFailureKind.SERVER_ERROR,
        ModelFailureKind.INVALID_RESPONSE,
    }
    fallback_eligible = retryable
    return ModelProviderError(
        kind,
        retryable=retryable,
        fallback_eligible=fallback_eligible,
    )


def test_retryable_failures_use_exponential_backoff_until_success() -> None:
    async def scenario() -> None:
        provider = ScriptedProvider(
            (
                failure(ModelFailureKind.RATE_LIMIT),
                failure(ModelFailureKind.SERVER_ERROR),
                answer(),
            )
        )
        sleeps: list[float] = []
        times = iter((0.0, 0.005, 1.0, 1.015, 2.0, 2.025))
        reliable = ReliableModelProvider(
            provider,
            policy=RetryPolicy(
                max_attempts=3,
                initial_backoff_seconds=0.25,
                max_backoff_seconds=4,
                jitter_ratio=0,
            ),
            sleep=lambda delay: _record_sleep(sleeps, delay),
            clock=lambda: next(times),
        )

        result = await reliable.decide(REQUEST)

        assert result.content == answer().content
        assert provider.calls == 3
        assert sleeps == [pytest.approx(0.25), pytest.approx(0.5)]
        metrics = reliable.metrics.snapshot()
        assert metrics.requests == 1
        assert metrics.provider_attempts == 3
        assert metrics.retries == 2
        assert metrics.failures == 2
        assert metrics.failures_by_kind == {
            ModelFailureKind.RATE_LIMIT: 1,
            ModelFailureKind.SERVER_ERROR: 1,
        }
        assert metrics.input_tokens == 3
        assert metrics.output_tokens == 2
        assert metrics.cost_usd == Decimal("0.1")
        assert metrics.p50_latency_ms == pytest.approx(15.0)
        assert metrics.p95_latency_ms == pytest.approx(24.0)

    asyncio.run(scenario())


def test_retry_backoff_applies_jitter_within_configured_ratio() -> None:
    async def scenario() -> None:
        sleeps: list[float] = []
        reliable = ReliableModelProvider(
            ScriptedProvider(
                (
                    failure(ModelFailureKind.RATE_LIMIT),
                    answer(),
                )
            ),
            policy=RetryPolicy(
                max_attempts=2,
                initial_backoff_seconds=0.25,
                max_backoff_seconds=4,
                jitter_ratio=0.2,
            ),
            sleep=lambda delay: _record_sleep(sleeps, delay),
            random_value=lambda: 1.0,
        )

        await reliable.decide(REQUEST)

        assert sleeps == [pytest.approx(0.3)]

    asyncio.run(scenario())


def test_timeout_after_retries_uses_fallback() -> None:
    async def scenario() -> None:
        provider = ScriptedProvider((failure(ModelFailureKind.TIMEOUT),) * 3)
        fallback = ScriptedProvider((answer(model="stable-fallback"),))
        times = iter((0.0, 0.010, 1.0, 1.020, 2.0, 2.030, 3.0, 3.040))
        reliable = ReliableModelProvider(
            provider,
            policy=RetryPolicy(
                max_attempts=3,
                initial_backoff_seconds=0,
                max_backoff_seconds=0,
                jitter_ratio=0,
            ),
            fallback=fallback,
            sleep=_no_sleep,
            clock=lambda: next(times),
        )

        result = await reliable.decide(REQUEST)

        assert result.model == "stable-fallback"
        assert result.primary_failure_kind == "timeout"
        assert result.primary_status_code is None
        assert provider.calls == 3
        assert fallback.calls == 1
        metrics = reliable.metrics.snapshot()
        assert metrics.fallback_attempts == 1
        assert metrics.fallback_successes == 1
        assert metrics.failures_by_kind[ModelFailureKind.TIMEOUT] == 3
        assert metrics.input_tokens == 3
        assert metrics.output_tokens == 2
        assert metrics.cost_usd == Decimal("0.1")
        assert metrics.p50_latency_ms == pytest.approx(25.0)
        assert metrics.p95_latency_ms == pytest.approx(38.5)

    asyncio.run(scenario())


def test_authentication_error_is_not_retried_or_fallbacked() -> None:
    async def scenario() -> None:
        error = failure(ModelFailureKind.AUTHENTICATION)
        provider = ScriptedProvider((error,))
        fallback = ScriptedProvider((answer(model="must-not-run"),))
        reliable = ReliableModelProvider(
            provider,
            policy=RetryPolicy(
                max_attempts=3,
                initial_backoff_seconds=0,
                max_backoff_seconds=0,
                jitter_ratio=0,
            ),
            fallback=fallback,
            sleep=_no_sleep,
        )

        with pytest.raises(ModelProviderError) as raised:
            await reliable.decide(REQUEST)

        assert raised.value.kind is ModelFailureKind.AUTHENTICATION
        assert provider.calls == 1
        assert fallback.calls == 0

    asyncio.run(scenario())


def test_unknown_exception_is_not_retried() -> None:
    async def scenario() -> None:
        error = RuntimeError("provider implementation bug")
        provider = ScriptedProvider((error, answer()))
        reliable = ReliableModelProvider(
            provider,
            policy=RetryPolicy(
                max_attempts=3,
                initial_backoff_seconds=0,
                max_backoff_seconds=0,
                jitter_ratio=0,
            ),
            sleep=_no_sleep,
        )

        with pytest.raises(RuntimeError, match="provider implementation bug"):
            await reliable.decide(REQUEST)

        assert provider.calls == 1
        assert reliable.metrics.snapshot().failures_by_kind[
            ModelFailureKind.UNKNOWN
        ] == 1

    asyncio.run(scenario())


def test_fallback_failure_returns_stable_error() -> None:
    async def scenario() -> None:
        fallback = ScriptedProvider((RuntimeError("fallback unavailable"),))
        reliable = ReliableModelProvider(
            ScriptedProvider((failure(ModelFailureKind.TIMEOUT),)),
            policy=RetryPolicy(
                max_attempts=1,
                initial_backoff_seconds=0,
                max_backoff_seconds=0,
                jitter_ratio=0,
            ),
            fallback=fallback,
            sleep=_no_sleep,
        )

        with pytest.raises(ModelProviderError) as raised:
            await reliable.decide(REQUEST)

        assert raised.value.kind is ModelFailureKind.FALLBACK_FAILED
        assert raised.value.retryable is False
        assert fallback.calls == 1
        assert reliable.metrics.snapshot().fallback_failures == 1

    asyncio.run(scenario())


def test_plain_text_and_native_tool_calls_are_valid_responses() -> None:
    async def scenario() -> None:
        provider = ScriptedProvider(
            (
                ModelResponse(content="plain markdown answer", input_tokens=2, output_tokens=1),
                ModelResponse(
                    blocks=(
                        ToolCallBlock(
                            provider_call_id="call-1",
                            tool_name="list_files",
                            arguments={"path": "."},
                        ),
                    ),
                    input_tokens=2,
                    output_tokens=1,
                ),
            )
        )
        reliable = ReliableModelProvider(
            provider,
            policy=RetryPolicy(
                max_attempts=2,
                initial_backoff_seconds=0,
                max_backoff_seconds=0,
                jitter_ratio=0,
            ),
            sleep=_no_sleep,
        )

        text = await reliable.decide(REQUEST)
        tool_call = await reliable.decide(REQUEST)

        assert text.text == "plain markdown answer"
        assert tool_call.tool_calls[0].provider_call_id == "call-1"
        assert provider.calls == 2
        assert reliable.metrics.snapshot().failures == 0

    asyncio.run(scenario())


def test_metrics_report_tokens_cost_and_latency_percentiles() -> None:
    async def scenario() -> None:
        provider = ScriptedProvider((answer(), answer(), answer(), answer()))
        times = iter((0.0, 0.010, 1.0, 1.020, 2.0, 2.030, 3.0, 3.040))
        reliable = ReliableModelProvider(
            provider,
            clock=lambda: next(times),
        )

        await reliable.decide(REQUEST)
        await reliable.decide(REQUEST)
        await reliable.decide(REQUEST)
        await reliable.decide(REQUEST)

        metrics = reliable.metrics.snapshot()
        assert metrics.requests == 4
        assert metrics.provider_attempts == 4
        assert metrics.input_tokens == 12
        assert metrics.output_tokens == 8
        assert metrics.cost_usd == Decimal("0.4")
        assert metrics.p50_latency_ms == pytest.approx(25.0)
        assert metrics.p95_latency_ms == pytest.approx(38.5)

    asyncio.run(scenario())


async def _no_sleep(delay: float) -> None:
    _ = delay


async def _record_sleep(target: list[float], delay: float) -> None:
    target.append(delay)
