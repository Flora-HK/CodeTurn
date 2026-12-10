import asyncio
import json

import httpx

from codeturn.adapters.model.openai_compatible import OpenAICompatibleProvider
from codeturn.domain.model import (
    ModelMessage,
    ModelRequest,
    ModelToolSpec,
    PromptRole,
    ToolCallBlock,
)


def test_openai_provider_sends_native_tool_protocol_and_parses_calls() -> None:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured.update(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "model": "test-model",
                "choices": [
                    {
                        "finish_reason": "tool_calls",
                        "message": {
                            "role": "assistant",
                            "content": None,
                            "tool_calls": [
                                {
                                    "id": "call-1",
                                    "type": "function",
                                    "function": {
                                        "name": "list_files",
                                        "arguments": '{"path":".","depth":1}',
                                    },
                                }
                            ],
                        },
                    }
                ],
                "usage": {
                    "prompt_tokens": 12,
                    "completion_tokens": 4,
                },
            },
        )

    provider = OpenAICompatibleProvider(
        base_url="https://model.invalid/v1",
        api_key="test-key",
        model="test-model",
        transport=httpx.MockTransport(handler),
    )
    request = ModelRequest(
        messages=(
            ModelMessage(
                role=PromptRole.ASSISTANT,
                content=None,
                tool_calls=(
                    ToolCallBlock(
                        provider_call_id="call-0",
                        tool_name="list_files",
                        arguments={"path": "."},
                    ),
                ),
            ),
            ModelMessage(
                role=PromptRole.TOOL,
                content='{"status":"SUCCEEDED"}',
                tool_call_id="call-0",
            ),
            ModelMessage(role=PromptRole.USER, content="inspect the repository"),
        ),
        tools=(
            ModelToolSpec(
                name="list_files",
                description="List workspace files.",
                parameters={
                    "type": "object",
                    "properties": {
                        "path": {"type": "string"},
                        "depth": {"type": "integer"},
                    },
                    "required": ["path"],
                    "additionalProperties": False,
                },
            ),
        ),
        max_output_tokens=100,
    )

    response = asyncio.run(provider.decide(request))

    tools = captured["tools"]
    messages = captured["messages"]
    assert tools == [
        {
            "type": "function",
            "function": {
                "name": "list_files",
                "description": "List workspace files.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string"},
                        "depth": {"type": "integer"},
                    },
                    "required": ["path"],
                    "additionalProperties": False,
                },
            },
        }
    ]
    assert messages[0]["tool_calls"][0]["id"] == "call-0"
    assert messages[1]["role"] == "tool"
    assert messages[1]["tool_call_id"] == "call-0"
    assert "response_format" not in captured
    assert response.finish_reason == "tool_calls"
    assert response.tool_calls == (
        ToolCallBlock(
            provider_call_id="call-1",
            tool_name="list_files",
            arguments={"path": ".", "depth": 1},
        ),
    )
    assert response.provider_payload is not None
