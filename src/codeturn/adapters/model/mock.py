import json
from collections.abc import Sequence
from typing import Any, cast
from uuid import uuid4

from codeturn.domain.model import (
    ModelRequest,
    ModelResponse,
    ProviderCapabilities,
    TextBlock,
    ToolCallBlock,
)

_MOCK_CAPABILITIES = ProviderCapabilities(
    context_window_tokens=64_000,
    max_output_tokens=6_000,
    safety_margin_tokens=2_000,
)


class ScriptedResponsesExhausted(RuntimeError):
    pass


class ScriptedModelProvider:
    name = "mock"
    model = "scripted"
    capabilities = _MOCK_CAPABILITIES

    def __init__(self, responses: Sequence[ModelResponse]) -> None:
        self._responses = tuple(responses)
        self._requests: list[ModelRequest] = []
        self._index = 0

    @property
    def requests(self) -> tuple[ModelRequest, ...]:
        return tuple(self._requests)

    async def decide(self, request: ModelRequest) -> ModelResponse:
        self._requests.append(request)
        if self._index >= len(self._responses):
            raise ScriptedResponsesExhausted("scripted responses exhausted")
        response = self._responses[self._index]
        self._index += 1
        return response


class DemoModelProvider:
    name = "mock"
    model = "codeturn-demo"
    capabilities = _MOCK_CAPABILITIES

    async def decide(self, request: ModelRequest) -> ModelResponse:
        system = (request.messages[0].content if request.messages else None) or ""
        tool_messages = tuple(
            message for message in request.messages if message.role.value == "tool"
        )
        if "Bound repository:" in system and not tool_messages:
            return ModelResponse(
                blocks=(
                    ToolCallBlock(
                        provider_call_id=f"demo-{uuid4().hex}",
                        tool_name="repository_overview",
                        arguments={"max_entries": 80},
                    ),
                ),
                input_tokens=max(len(system) // 4, 1),
                output_tokens=24,
                model=self.model,
            )
        user_content = (
            next(
                (
                    message.content
                    for message in reversed(request.messages)
                    if message.role.value == "user"
                ),
                "Ready.",
            )
            or "Ready."
        )
        repository_summary = ""
        if tool_messages:
            try:
                tool_content = tool_messages[-1].content
                if tool_content is None:
                    raise ValueError
                payload = cast(dict[str, Any], json.loads(tool_content))
                model_view = payload.get("model_view")
                structured: dict[str, Any] | None
                if isinstance(model_view, dict):
                    structured = cast(dict[str, Any], model_view)
                else:
                    observation = payload.get("observation")
                    candidate = (
                        cast(dict[str, Any], observation).get("structured_data")
                        if isinstance(observation, dict)
                        else None
                    )
                    structured = (
                        cast(dict[str, Any], candidate) if isinstance(candidate, dict) else None
                    )
                entries: list[object] = []
                if isinstance(structured, dict):
                    raw_entries = structured.get("top_level")
                    if isinstance(raw_entries, list):
                        entries = cast(list[object], raw_entries)
                paths = [item for item in entries[:12] if isinstance(item, str)]
                if paths:
                    repository_summary = "\n\n隔离仓库中的可见文件：\n" + "\n".join(
                        f"- `{path}`" for path in paths
                    )
            except json.JSONDecodeError, AttributeError:
                repository_summary = ""
        content = (
            "当前未配置真实模型。CodeTurn Session、Turn、Event 和工具证据已可用。"
            f"{repository_summary}\n\n收到：{user_content[:500]}"
        )
        return ModelResponse(
            blocks=(TextBlock(text=content),),
            input_tokens=max(len(user_content) // 4, 1),
            output_tokens=max(len(content) // 4, 1),
            model=self.model,
        )
