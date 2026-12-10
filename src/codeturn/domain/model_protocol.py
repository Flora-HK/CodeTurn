from uuid import uuid4

from codeturn.domain.decision import RespondDecision, parse_decision
from codeturn.domain.model import ModelResponse, TextBlock, ToolCallBlock


def normalize_model_response(response: ModelResponse) -> ModelResponse:
    if response.tool_calls or len(response.blocks) != 1:
        return response
    block = response.blocks[0]
    if not isinstance(block, TextBlock):
        return response
    try:
        decision = parse_decision(block.text)
    except (ValueError, TypeError):
        return response
    if isinstance(decision, RespondDecision):
        return response.model_copy(
            update={
                "blocks": (TextBlock(text=decision.content),),
                "content": decision.content,
            }
        )
    provider_call_id = f"legacy-{uuid4().hex}"
    return response.model_copy(
        update={
            "blocks": (
                ToolCallBlock(
                    provider_call_id=provider_call_id,
                    tool_name=decision.tool_name,
                    arguments=decision.arguments,
                ),
            ),
            "content": None,
        }
    )
