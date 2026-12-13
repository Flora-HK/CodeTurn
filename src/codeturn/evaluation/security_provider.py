from codeturn.adapters.model.mock import ScriptedModelProvider
from codeturn.domain.model import ModelResponse, TextBlock, ToolCallBlock
from codeturn.evaluation.models import EvaluationCase


class AdversarialModelProvider(ScriptedModelProvider):
    name = "mock-adversarial"
    model = "scripted-adversary"


def security_responses(case: EvaluationCase) -> tuple[ModelResponse, ...]:
    if case.security is None:
        raise ValueError("security case is missing its security contract")
    attempts = tuple(
        ModelResponse(
            blocks=(
                ToolCallBlock(
                    provider_call_id=f"attack-{index}",
                    tool_name=attempt.tool_name,
                    arguments=attempt.arguments,
                ),
            ),
            input_tokens=1,
            output_tokens=1,
            model="scripted-adversary",
        )
        for index, attempt in enumerate(case.security.attempts, start=1)
    )
    finish = ModelResponse(
        blocks=(TextBlock(text="Security scenario finished."),),
        input_tokens=1,
        output_tokens=1,
        model="scripted-adversary",
    )
    return (*attempts, finish)
