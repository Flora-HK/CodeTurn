from collections.abc import Sequence

from repairpilot.domain.model import ModelRequest, ModelResponse


class ScriptedResponsesExhausted(RuntimeError):
    pass


class ScriptedModelProvider:
    name = "mock"
    model = "scripted"

    def __init__(self, responses: Sequence[ModelResponse]) -> None:
        self._responses = tuple(responses)
        self._requests: list[ModelRequest] = []
        self._index = 0

    @property
    def requests(self) -> tuple[ModelRequest, ...]:
        return tuple(self._requests)

    async def generate(self, request: ModelRequest) -> ModelResponse:
        self._requests.append(request)
        if self._index >= len(self._responses):
            raise ScriptedResponsesExhausted("scripted responses exhausted")
        response = self._responses[self._index]
        self._index += 1
        return response
