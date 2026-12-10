from codeturn.domain.model import (
    ModelRequest,
    ModelResponse,
    ProviderCapabilities,
    TextBlock,
)


class FallbackModelProvider:
    name = "fallback"
    model = "codeturn-fallback"
    capabilities = ProviderCapabilities(
        context_window_tokens=64_000,
        max_output_tokens=6_000,
        safety_margin_tokens=2_000,
    )

    async def decide(self, request: ModelRequest) -> ModelResponse:
        content = (
            "主模型暂时不可用，本轮已降级为确定性响应。已完成的工具证据仍保存在"
            " Session Event 中；请稍后重试尚未完成的任务。"
        )
        return ModelResponse(
            blocks=(TextBlock(text=content),),
            input_tokens=max(
                sum(len(message.content or "") for message in request.messages) // 4,
                1,
            ),
            output_tokens=max(len(content) // 4, 1),
            model=self.model,
        )
