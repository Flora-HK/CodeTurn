from decimal import Decimal
from typing import Any, Literal

import httpx

from repairpilot.domain.model import ModelRequest, ModelResponse


class ProviderError(RuntimeError):
    pass


class ProviderResponseError(ProviderError):
    pass


class ProviderProtocolError(ProviderError):
    pass


class ProviderTransportError(ProviderError):
    pass


class OpenAICompatibleProvider:
    name = "openai-compatible"

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        temperature: float = 0.0,
        thinking: Literal["enabled", "disabled"] | None = None,
        json_mode: bool = False,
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
        self._thinking = thinking
        self._json_mode = json_mode
        self._timeout_seconds = timeout_seconds
        self._input_rate = input_cost_per_million_usd
        self._output_rate = output_cost_per_million_usd
        self._transport = transport

    async def generate(self, request: ModelRequest) -> ModelResponse:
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
        if self._thinking is not None:
            payload["thinking"] = {"type": self._thinking}
        if self._json_mode:
            payload["response_format"] = {"type": "json_object"}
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
        except httpx.HTTPError:
            raise ProviderTransportError("model request failed") from None
        if not response.is_success:
            raise ProviderResponseError(f"model provider returned HTTP {response.status_code}")
        try:
            data = response.json()
            content = data["choices"][0]["message"]["content"]
            prompt_tokens = data["usage"]["prompt_tokens"]
            completion_tokens = data["usage"]["completion_tokens"]
        except KeyError, IndexError, TypeError, ValueError:
            raise ProviderProtocolError("model provider response is invalid") from None
        if not isinstance(content, str) or not content:
            raise ProviderProtocolError("model provider content is invalid")
        if (
            not isinstance(prompt_tokens, int)
            or isinstance(prompt_tokens, bool)
            or prompt_tokens < 0
            or not isinstance(completion_tokens, int)
            or isinstance(completion_tokens, bool)
            or completion_tokens < 0
        ):
            raise ProviderProtocolError("model provider usage is invalid")
        response_model = data.get("model")
        measured_model = (
            response_model if isinstance(response_model, str) and response_model else self.model
        )
        return ModelResponse(
            content=content,
            input_tokens=prompt_tokens,
            output_tokens=completion_tokens,
            cost_usd=self._cost(prompt_tokens, completion_tokens),
            model=measured_model,
        )

    def _cost(self, input_tokens: int, output_tokens: int) -> Decimal | None:
        if self._input_rate is None or self._output_rate is None:
            return None
        return (
            Decimal(input_tokens) * self._input_rate + Decimal(output_tokens) * self._output_rate
        ) / Decimal(1_000_000)
