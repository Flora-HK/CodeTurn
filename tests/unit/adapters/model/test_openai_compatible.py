import json
from collections.abc import Callable

import httpx
import pytest

from codeturn.adapters.model.openai_compatible import OpenAICompatibleProvider
from codeturn.domain.model import ModelRequest
from codeturn.ports.model_provider import ModelFailureKind, ModelProviderError

REQUEST = ModelRequest(
    messages=({"role": "user", "content": "Return a decision"},),
    max_output_tokens=100,
)


def provider(handler: Callable[[httpx.Request], httpx.Response]) -> OpenAICompatibleProvider:
    return OpenAICompatibleProvider(
        base_url="https://model.invalid/v1",
        api_key="test-key",
        model="test-model",
        timeout_seconds=1,
        transport=httpx.MockTransport(handler),
    )


@pytest.mark.parametrize(
    ("status_code", "kind", "retryable", "fallback_eligible"),
    (
        (429, ModelFailureKind.RATE_LIMIT, True, True),
        (503, ModelFailureKind.SERVER_ERROR, True, True),
        (401, ModelFailureKind.AUTHENTICATION, False, False),
        (400, ModelFailureKind.CLIENT_ERROR, False, False),
    ),
)
def test_http_failures_are_classified(
    status_code: int,
    kind: ModelFailureKind,
    retryable: bool,
    fallback_eligible: bool,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        _ = request
        return httpx.Response(status_code)

    with pytest.raises(ModelProviderError) as raised:
        asyncio_run(provider(handler).decide(REQUEST))

    assert raised.value.kind is kind
    assert raised.value.retryable is retryable
    assert raised.value.fallback_eligible is fallback_eligible


def test_timeout_is_retryable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow provider", request=request)

    with pytest.raises(ModelProviderError) as raised:
        asyncio_run(provider(handler).decide(REQUEST))

    assert raised.value.kind is ModelFailureKind.TIMEOUT
    assert raised.value.retryable is True
    assert raised.value.fallback_eligible is True


def test_context_length_error_is_classified_as_non_retryable_overflow() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        _ = request
        return httpx.Response(
            400,
            json={
                "error": {
                    "message": "maximum context length exceeded",
                    "code": "context_length_exceeded",
                }
            },
        )

    with pytest.raises(ModelProviderError) as raised:
        asyncio_run(provider(handler).decide(REQUEST))

    assert raised.value.kind is ModelFailureKind.CONTEXT_OVERFLOW
    assert raised.value.retryable is False
    assert raised.value.fallback_eligible is False


def test_plain_text_context_length_error_is_classified_as_overflow() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        _ = request
        return httpx.Response(400, text="prompt is too long")

    with pytest.raises(ModelProviderError) as raised:
        asyncio_run(provider(handler).decide(REQUEST))

    assert raised.value.kind is ModelFailureKind.CONTEXT_OVERFLOW


def test_connection_error_is_retryable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    with pytest.raises(ModelProviderError) as raised:
        asyncio_run(provider(handler).decide(REQUEST))

    assert raised.value.kind is ModelFailureKind.CONNECTION
    assert raised.value.retryable is True
    assert raised.value.fallback_eligible is True


def test_malformed_json_is_retryable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        _ = request
        return httpx.Response(200, text="not-json")

    with pytest.raises(ModelProviderError) as raised:
        asyncio_run(provider(handler).decide(REQUEST))

    assert raised.value.kind is ModelFailureKind.INVALID_RESPONSE
    assert raised.value.retryable is True
    assert raised.value.fallback_eligible is True


def test_plain_text_request_does_not_force_json_mode() -> None:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured.update(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "model": "test-model",
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": "你好"},
                    }
                ],
                "usage": {"prompt_tokens": 4, "completion_tokens": 2},
            },
        )

    response = asyncio_run(provider(handler).decide(REQUEST))

    assert response.text == "你好"
    assert "response_format" not in captured


def asyncio_run(awaitable):
    import asyncio

    return asyncio.run(awaitable)
