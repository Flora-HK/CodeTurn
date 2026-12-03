import json

from codeturn.domain.model import ModelRequest, ModelResponse


class FallbackModelProvider:
    name = "fallback"
    model = "codeturn-fallback"

    async def decide(self, request: ModelRequest) -> ModelResponse:
        content = json.dumps(
            {
                "type": "RESPOND",
                "schema_version": "codeturn-v1",
                "content": (
                    "主模型暂时不可用，本轮已降级为确定性响应。已完成的工具证据仍保存在"
                    " Session Event 中；请稍后重试尚未完成的任务。"
                ),
            },
            ensure_ascii=False,
        )
        return ModelResponse(
            content=content,
            input_tokens=max(sum(len(message.content) for message in request.messages) // 4, 1),
            output_tokens=max(len(content) // 4, 1),
            model=self.model,
        )
