from typing import Protocol, runtime_checkable

from codeturn.domain.model import ModelRequest, ModelResponse


@runtime_checkable
class ModelProvider(Protocol):
    name: str
    model: str

    async def decide(self, request: ModelRequest) -> ModelResponse: ...
