from decimal import Decimal
from typing import Any, Literal

import httpx

from codeturn.domain.model import ModelRequest, ModelResponse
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
        self._input_rate = input_cost_per_million_usd
        self._output_rate = output_cost_per_million_usd
        self._transport = transport

    async def decide(self, request: ModelRequest) -> ModelResponse:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {
                    "role": message.role.value,
                    "content": message.content,
                    **({"name": message.name} if message.name is not None else {}),
                }
                for message in request.messages
            ],
            "temperature": (
                request.temperature if request.temperature is not None else self._temperature
            ),
            "max_tokens": request.max_output_tokens,
            "stream": False,
        }
        if self._json_mode:
            payload["response_format"] = {"type": "json_object"}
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
            raise ModelProviderError(
                _failure_kind(response.status_code),
                status_code=response.status_code,
            )
        try:
            body = response.json()
            content = body["choices"][0]["message"]["content"]
            input_tokens = body["usage"]["prompt_tokens"]
            output_tokens = body["usage"]["completion_tokens"]
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise ModelProviderError(ModelFailureKind.INVALID_RESPONSE) from exc
        if not isinstance(content, str) or not content:
            raise ModelProviderError(ModelFailureKind.INVALID_RESPONSE)
        if not isinstance(input_tokens, int) or not isinstance(output_tokens, int):
            raise ModelProviderError(ModelFailureKind.INVALID_RESPONSE)
        return ModelResponse(
            content=content,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_usd=self._cost(input_tokens, output_tokens),
            model=body.get("model") if isinstance(body.get("model"), str) else self.model,
        )

    def _cost(self, input_tokens: int, output_tokens: int) -> Decimal | None:
        if self._input_rate is None or self._output_rate is None:
            return None
        return (
            Decimal(input_tokens) * self._input_rate + Decimal(output_tokens) * self._output_rate
        ) / Decimal(1_000_000)


def _failure_kind(status_code: int) -> ModelFailureKind:
    if status_code == 429:
        return ModelFailureKind.RATE_LIMIT
    if status_code in {408, 504}:
        return ModelFailureKind.TIMEOUT
    if status_code in {401, 403}:
        return ModelFailureKind.AUTHENTICATION
    if status_code >= 500:
        return ModelFailureKind.SERVER_ERROR
    return ModelFailureKind.CLIENT_ERROR
