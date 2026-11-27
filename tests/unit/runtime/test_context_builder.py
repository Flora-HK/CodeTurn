from repairpilot.domain.enums import MessageRole, ToolCallStatus
from repairpilot.domain.tooling import Observation
from repairpilot.runtime.context_builder import ContextBuilder
from tests.support.factories import make_run


def observation(index: int, summary: str | None = None) -> Observation:
    return Observation(
        status=ToolCallStatus.SUCCEEDED,
        summary=summary or f"result {index}",
        structured_data={"index": index},
    )


def test_context_is_stable_and_keeps_observation_order() -> None:
    request = ContextBuilder().build(
        make_run(),
        (observation(1), observation(2)),
        remaining_output_tokens=500,
    )
    assert request.messages[0].role is MessageRole.SYSTEM
    assert request.messages[1].role is MessageRole.USER
    assert request.messages[1].content.index("result 1") < request.messages[1].content.index(
        "result 2"
    )
    assert request.temperature == 0.0
    assert request.max_output_tokens == 500


def test_context_keeps_only_recent_observations() -> None:
    request = ContextBuilder().build(
        make_run(),
        tuple(observation(index) for index in range(25)),
        remaining_output_tokens=500,
    )
    content = request.messages[1].content
    assert "result 0" not in content
    assert "result 24" in content


def test_context_never_exceeds_character_budget() -> None:
    observations = tuple(observation(index, "x" * 8_000) for index in range(5))
    request = ContextBuilder().build(
        make_run(),
        observations,
        remaining_output_tokens=500,
    )
    total = sum(len(message.content) for message in request.messages)
    assert total <= 24_000
