from repairpilot.domain.enums import MessageRole
from repairpilot.domain.model import ModelMessage, ModelRequest
from repairpilot.runtime.token_estimator import TokenEstimator


def test_empty_text_estimates_zero_tokens() -> None:
    assert TokenEstimator().estimate_text("") == 0


def test_ascii_text_rounds_up_conservatively() -> None:
    estimator = TokenEstimator()
    assert estimator.estimate_text("a") == 1
    assert estimator.estimate_text("abcd") == 1
    assert estimator.estimate_text("abcde") == 2


def test_non_ascii_text_counts_one_token_per_character() -> None:
    assert TokenEstimator().estimate_text("中文") == 2


def test_mixed_text_combines_ascii_and_non_ascii_cost() -> None:
    assert TokenEstimator().estimate_text("ab中文") == 3


def test_request_adds_message_structure_overhead() -> None:
    request = ModelRequest(
        messages=(
            ModelMessage(role=MessageRole.SYSTEM, content="abcd"),
            ModelMessage(role=MessageRole.USER, content="中文"),
        ),
        max_output_tokens=1,
    )
    assert TokenEstimator().estimate_request(request) == 11
