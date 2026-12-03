import asyncio

import pytest

from codeturn.adapters.model.fallback import FallbackModelProvider
from codeturn.composition import reliable_provider_from_settings
from codeturn.config.settings import Settings
from codeturn.domain.decision import RespondDecision, parse_decision
from codeturn.domain.model import ModelRequest, ModelResponse
from codeturn.ports.model_provider import ModelFailureKind, ModelProviderError

REQUEST = ModelRequest(
    messages=({"role": "user", "content": "Inspect the repository"},),
    max_output_tokens=100,
)


class AlwaysTimeoutProvider:
    name = "timeout-primary"
    model = "timeout-v1"

    def __init__(self) -> None:
        self.calls = 0

    async def decide(self, request: ModelRequest) -> ModelResponse:
        _ = request
        self.calls += 1
        raise ModelProviderError(ModelFailureKind.TIMEOUT)


def test_settings_wire_retry_budget_and_stable_fallback() -> None:
    async def scenario() -> None:
        primary = AlwaysTimeoutProvider()
        settings = Settings(
            _env_file=None,  # pyright: ignore[reportCallIssue]
            model_max_retries=1,
            model_retry_base_delay_seconds=0,
            model_retry_max_delay_seconds=0,
            model_retry_jitter_ratio=0,
            model_fallback_provider="mock",
        )
        reliable = reliable_provider_from_settings(primary, settings)

        response = await reliable.decide(REQUEST)

        assert primary.calls == 2
        assert response.model == "codeturn-fallback"
        assert reliable.metrics.snapshot().fallback_successes == 1

    asyncio.run(scenario())


def test_stable_fallback_returns_a_valid_respond_decision() -> None:
    async def scenario() -> None:
        response = await FallbackModelProvider().decide(REQUEST)
        decision = parse_decision(response.content)
        assert isinstance(decision, RespondDecision)
        assert "降级" in decision.content

    asyncio.run(scenario())


def test_fallback_can_be_disabled() -> None:
    async def scenario() -> None:
        primary = AlwaysTimeoutProvider()
        settings = Settings(
            _env_file=None,  # pyright: ignore[reportCallIssue]
            model_max_retries=0,
            model_fallback_provider="none",
        )
        reliable = reliable_provider_from_settings(primary, settings)

        with pytest.raises(ModelProviderError) as raised:
            await reliable.decide(REQUEST)

        assert raised.value.kind is ModelFailureKind.TIMEOUT
        assert primary.calls == 1

    asyncio.run(scenario())
