import json
from collections.abc import Sequence
from typing import Any, cast

from codeturn.domain.model import ModelRequest, ModelResponse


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

    async def decide(self, request: ModelRequest) -> ModelResponse:
        system = request.messages[0].content if request.messages else ""
        tool_messages = tuple(
            message for message in request.messages if message.role.value == "tool"
        )
        if "Bound repository:" in system and not tool_messages:
            content = json.dumps(
                {
                    "type": "CALL_TOOL",
                    "schema_version": "codeturn-v1",
                    "tool_name": "list_files",
                    "arguments": {
                        "path": ".",
                        "recursive": True,
                        "max_entries": 80,
                    },
                    "reason": "Inspect the bound repository structure",
                },
                ensure_ascii=False,
            )
            return ModelResponse(
                content=content,
                input_tokens=max(len(system) // 4, 1),
                output_tokens=max(len(content) // 4, 1),
                model=self.model,
            )
        user_content = next(
            (
                message.content
                for message in reversed(request.messages)
                if message.role.value == "user"
            ),
            "Ready.",
        )
        repository_summary = ""
        if tool_messages:
            try:
                evidence = cast(dict[str, Any], json.loads(tool_messages[-1].content))
                structured = evidence.get("structured_data")
                entries: list[object] = []
                if isinstance(structured, dict):
                    raw_entries = cast(dict[str, Any], structured).get("entries")
                    if isinstance(raw_entries, list):
                        entries = cast(list[object], raw_entries)
                paths: list[str] = []
                for raw_item in entries[:12]:
                    if not isinstance(raw_item, dict):
                        continue
                    path = cast(dict[str, Any], raw_item).get("path")
                    if isinstance(path, str):
                        paths.append(path)
                if paths:
                    repository_summary = (
                        "\n\n隔离仓库中的可见文件：\n"
                        + "\n".join(f"- `{path}`" for path in paths)
                    )
            except (json.JSONDecodeError, AttributeError):
                repository_summary = ""
        content = json.dumps(
            {
                "type": "RESPOND",
                "schema_version": "codeturn-v1",
                "content": (
                    "当前未配置真实模型。CodeTurn Session、Turn、Event 和工具证据已可用。"
                    f"{repository_summary}\n\n收到：{user_content[:500]}"
                ),
            },
            ensure_ascii=False,
        )
        return ModelResponse(
            content=content,
            input_tokens=max(len(user_content) // 4, 1),
            output_tokens=max(len(content) // 4, 1),
            model=self.model,
        )
