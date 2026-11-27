import asyncio

import pytest

from repairpilot.adapters.model.mock import (
    ScriptedModelProvider,
    ScriptedResponsesExhausted,
)
from repairpilot.domain.enums import MessageRole
from repairpilot.domain.model import ModelMessage, ModelRequest, ModelResponse


def request(content: str) -> ModelRequest:
    return ModelRequest(
        messages=(ModelMessage(role=MessageRole.USER, content=content),),
        max_output_tokens=100,
    )


def test_provider_returns_scripted_responses_in_order() -> None:
    async def scenario() -> None:
        provider = ScriptedModelProvider(
            (
                ModelResponse(content="first", input_tokens=1, output_tokens=1),
                ModelResponse(content="second", input_tokens=2, output_tokens=2),
            )
        )
        assert (await provider.generate(request("one"))).content == "first"
        assert (await provider.generate(request("two"))).content == "second"
        assert provider.requests == (request("one"), request("two"))

    asyncio.run(scenario())


def test_provider_reports_exhausted_script() -> None:
    async def scenario() -> None:
        provider = ScriptedModelProvider(())
        with pytest.raises(ScriptedResponsesExhausted):
            await provider.generate(request("one"))

    asyncio.run(scenario())
