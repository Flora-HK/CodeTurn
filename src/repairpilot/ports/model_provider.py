from typing import Protocol, runtime_checkable

from repairpilot.domain.model import ModelRequest, ModelResponse


@runtime_checkable
class ModelProvider(Protocol):
    async def generate(self, request: ModelRequest) -> ModelResponse: ...
