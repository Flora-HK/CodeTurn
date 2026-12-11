import json
from decimal import Decimal
from typing import Any, Literal, cast

import httpx

from codeturn.domain.model import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    ProviderCapabilities,
    TextBlock,
    ToolCallBlock,
)
from codeturn.ports.model_provider import ModelFailureKind, ModelProviderError

ProviderError = ModelProviderError


class OpenAICompatibleProvider:
    name = "openai-compatible"

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        temperature: float = 0.0,
        json_mode: bool = True,
        thinking: Literal["enabled", "disabled"] | None = None,
        timeout_seconds: float = 60.0,
        context_window_tokens: int = 128_000,
        provider_max_output_tokens: int = 16_000,
        safety_margin_tokens: int = 4_000,
        input_cost_per_million_usd: Decimal | None = None,
        output_cost_per_million_usd: Decimal | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        normalized = base_url.rstrip("/")
        if not normalized.startswith(("http://", "https://")):
            raise ValueError("model base URL must use http or https")
        self._endpoint = f"{normalized}/chat/completions"
        self._api_key = api_key
        self.model = model
        self._temperature = temperature
        self._json_mode = json_mode
        self._thinking = thinking
        self._timeout_seconds = timeout_seconds
        self.capabilities = ProviderCapabilities(
            context_window_tokens=context_window_tokens,
            max_output_tokens=provider_max_output_tokens,
            safety_margin_tokens=safety_margin_tokens,
        )
        self._input_rate = input_cost_per_million_usd
        self._output_rate = output_cost_per_million_usd
        self._transport = transport

    async def decide(self, request: ModelRequest) -> ModelResponse:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [_message_payload(message) for message in request.messages],
            "temperature": (
                request.temperature if request.temperature is not None else self._temperature
            ),
            "max_tokens": request.max_output_tokens,
            "stream": False,
        }
        if request.tools:
            payload["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": tool.name,
                        "description": tool.description,
                        "parameters": tool.parameters,
                    },
                }
                for tool in request.tools
            ]
        if self._thinking is not None:
            payload["thinking"] = {"type": self._thinking}
        try:
            async with httpx.AsyncClient(
                timeout=self._timeout_seconds,
                transport=self._transport,
            ) as client:
                response = await client.post(
                    self._endpoint,
                    headers={
                        "Authorization": f"Bearer {self._api_key}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                )
        except httpx.TimeoutException as exc:
            raise ModelProviderError(ModelFailureKind.TIMEOUT) from exc
        except httpx.RequestError as exc:
            raise ModelProviderError(ModelFailureKind.CONNECTION) from exc
        if not response.is_success:
            error_body = _json_object_or_empty(response)
            raise ModelProviderError(
                _failure_kind(response.status_code, error_body),
                status_code=response.status_code,
            )
        try:
            raw_body = response.json()
            if not isinstance(raw_body, dict):
                raise ValueError
            body = cast(dict[str, Any], raw_body)
            raw_choice = body["choices"][0]
            raw_message = raw_choice["message"]
            if not isinstance(raw_choice, dict) or not isinstance(raw_message, dict):
                raise ValueError
            choice = cast(dict[str, Any], raw_choice)
            message = cast(dict[str, Any], raw_message)
            content = message.get("content")
            input_tokens = body["usage"]["prompt_tokens"]
            output_tokens = body["usage"]["completion_tokens"]
            raw_tool_calls = cast(object, message.get("tool_calls") or [])
        except (KeyError, IndexError, TypeError, ValueError, AttributeError) as exc:
            raise ModelProviderError(ModelFailureKind.INVALID_RESPONSE) from exc
        if content is not None and not isinstance(content, str):
            raise ModelProviderError(ModelFailureKind.INVALID_RESPONSE)
        if not isinstance(input_tokens, int) or not isinstance(output_tokens, int):
            raise ModelProviderError(ModelFailureKind.INVALID_RESPONSE)
        if not isinstance(raw_tool_calls, list):
            raise ModelProviderError(ModelFailureKind.INVALID_RESPONSE)
        blocks: list[TextBlock | ToolCallBlock] = []
        if isinstance(content, str) and content:
            blocks.append(TextBlock(text=content))
        try:
            for raw_item in cast(list[object], raw_tool_calls):
                if not isinstance(raw_item, dict):
                    raise ValueError
                item = cast(dict[str, Any], raw_item)
                call_id = item["id"]
                raw_function = item["function"]
                if not isinstance(raw_function, dict):
                    raise ValueError
                function = cast(dict[str, Any], raw_function)
                tool_name = function["name"]
                raw_arguments = function["arguments"]
                if (
                    item.get("type") != "function"
                    or not isinstance(call_id, str)
                    or not call_id
                    or not isinstance(tool_name, str)
                    or not tool_name
                    or not isinstance(raw_arguments, str)
                ):
                    raise ValueError
                arguments = json.loads(raw_arguments)
                if not isinstance(arguments, dict):
                    raise ValueError
                blocks.append(
                    ToolCallBlock(
                        provider_call_id=call_id,
                        tool_name=tool_name,
                        arguments=cast(dict[str, Any], arguments),
                    )
                )
        except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
            raise ModelProviderError(ModelFailureKind.INVALID_RESPONSE) from exc
        if not blocks:
            raise ModelProviderError(ModelFailureKind.INVALID_RESPONSE)
        return ModelResponse(
            blocks=tuple(blocks),
            content=content if isinstance(content, str) and content else None,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_usd=self._cost(input_tokens, output_tokens),
            model=body.get("model") if isinstance(body.get("model"), str) else self.model,
            finish_reason=(
                choice.get("finish_reason")
                if isinstance(choice.get("finish_reason"), str)
                else None
            ),
            provider_payload=body,
        )

    def _cost(self, input_tokens: int, output_tokens: int) -> Decimal | None:
        if self._input_rate is None or self._output_rate is None:
            return None
        return (
            Decimal(input_tokens) * self._input_rate + Decimal(output_tokens) * self._output_rate
        ) / Decimal(1_000_000)


def _failure_kind(
    status_code: int,
    error_body: dict[str, Any] | None = None,
) -> ModelFailureKind:
    error_text = json.dumps(error_body or {}, ensure_ascii=False).casefold()
    if status_code in {400, 413} and any(
        marker in error_text
        for marker in (
            "maximum context length",
            "context_length_exceeded",
            "prompt is too long",
            "too many tokens",
        )
    ):
        return ModelFailureKind.CONTEXT_OVERFLOW
    if status_code == 429:
        return ModelFailureKind.RATE_LIMIT
    if status_code in {408, 504}:
        return ModelFailureKind.TIMEOUT
    if status_code in {401, 403}:
        return ModelFailureKind.AUTHENTICATION
    if status_code >= 500:
        return ModelFailureKind.SERVER_ERROR
    return ModelFailureKind.CLIENT_ERROR


def _json_object_or_empty(response: httpx.Response) -> dict[str, Any]:
    try:
        value = response.json()
    except ValueError:
        return {}
    return cast(dict[str, Any], value) if isinstance(value, dict) else {}


def _message_payload(message: ModelMessage) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "role": message.role.value,
        "content": message.content,
    }
    if message.name is not None:
        payload["name"] = message.name
    if message.tool_call_id is not None:
        payload["tool_call_id"] = message.tool_call_id
    if message.tool_calls:
        payload["tool_calls"] = [
            {
                "id": call.provider_call_id,
                "type": "function",
                "function": {
                    "name": call.tool_name,
                    "arguments": json.dumps(
                        call.arguments,
                        ensure_ascii=False,
                        separators=(",", ":"),
                    ),
                },
            }
            for call in message.tool_calls
        ]
    return payload
