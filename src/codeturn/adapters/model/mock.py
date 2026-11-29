import json
from collections.abc import Sequence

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
        user_content = next(
            (
                message.content
                for message in reversed(request.messages)
                if message.role.value == "user"
            ),
            "Ready.",
        )
        content = json.dumps(
            {
                "type": "RESPOND",
                "schema_version": "codeturn-v1",
                "content": (
                    "当前未配置真实模型。CodeTurn Session、Turn、Event 和消息投影已可用。\n\n"
                    f"收到：{user_content[:500]}"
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
