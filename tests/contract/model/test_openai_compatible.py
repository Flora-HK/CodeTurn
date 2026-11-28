import asyncio
import json
from collections.abc import Callable
from decimal import Decimal
from typing import Any, cast

import httpx
import pytest

from repairpilot.adapters.model.openai_compatible import (
    OpenAICompatibleProvider,
    ProviderProtocolError,
    ProviderResponseError,
)
from repairpilot.domain.enums import MessageRole
from repairpilot.domain.model import ModelMessage, ModelRequest


def request() -> ModelRequest:
    return ModelRequest(
        messages=(
            ModelMessage(role=MessageRole.SYSTEM, content="system"),
            ModelMessage(role=MessageRole.USER, content="private prompt"),
        ),
        max_output_tokens=321,
        temperature=0.2,
    )


def provider(
    handler: Callable[[httpx.Request], httpx.Response],
) -> OpenAICompatibleProvider:
    return OpenAICompatibleProvider(
        base_url="https://model.example/v1",
        api_key="secret-model-key",
        model="generic-model",
        timeout_seconds=5,
        thinking="disabled",
        json_mode=True,
        input_cost_per_million_usd=Decimal("1.00"),
        output_cost_per_million_usd=Decimal("2.00"),
        transport=httpx.MockTransport(handler),
    )


def test_request_and_response_mapping() -> None:
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["authorization"] = request.headers["Authorization"]
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "model": "measured-model",
                "choices": [{"message": {"content": '{"type":"FINISH"}'}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 20},
            },
        )

    response = asyncio.run(provider(handler).generate(request()))

    assert captured["url"] == "https://model.example/v1/chat/completions"
    assert captured["authorization"] == "Bearer secret-model-key"
    body = cast(dict[str, Any], captured["body"])
    assert body["model"] == "generic-model"
    assert body["temperature"] == 0.2
    assert body["thinking"] == {"type": "disabled"}
    assert body["response_format"] == {"type": "json_object"}
    assert body["max_tokens"] == 321
    assert body["messages"][1]["content"] == "private prompt"
    assert response.content == '{"type":"FINISH"}'
    assert response.input_tokens == 10
    assert response.output_tokens == 20
    assert response.cost_usd == Decimal("0.000050")
    assert response.model == "measured-model"


def test_non_success_response_does_not_expose_body_or_key() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        _ = request
        return httpx.Response(401, text="secret-model-key private prompt")

    with pytest.raises(ProviderResponseError) as captured:
        asyncio.run(provider(handler).generate(request()))

    assert "401" in str(captured.value)
    assert "secret-model-key" not in str(captured.value)
    assert "private prompt" not in str(captured.value)


def test_invalid_json_or_missing_usage_is_protocol_error() -> None:
    def invalid_json(request: httpx.Request) -> httpx.Response:
        _ = request
        return httpx.Response(200, text="not json")

    with pytest.raises(ProviderProtocolError):
        asyncio.run(provider(invalid_json).generate(request()))

    def missing_usage(request: httpx.Request) -> httpx.Response:
        _ = request
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "{}"}}]},
        )

    with pytest.raises(ProviderProtocolError):
        asyncio.run(provider(missing_usage).generate(request()))
