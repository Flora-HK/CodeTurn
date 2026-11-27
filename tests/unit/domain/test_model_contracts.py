from decimal import Decimal

import pytest
from pydantic import ValidationError

from repairpilot.domain.enums import MessageRole
from repairpilot.domain.model import ModelMessage, ModelRequest, ModelResponse


def test_model_request_rejects_empty_messages() -> None:
    with pytest.raises(ValidationError):
        ModelRequest(messages=(), max_output_tokens=100)


def test_model_response_preserves_usage() -> None:
    response = ModelResponse(
        content='{"type":"FINISH"}',
        input_tokens=10,
        output_tokens=5,
        cost_usd=Decimal("0.01"),
    )
    assert response.output_tokens == 5
    assert response.cost_usd == Decimal("0.01")


def test_model_message_role_is_controlled() -> None:
    message = ModelMessage(role=MessageRole.USER, content="fix the test")
    assert message.role is MessageRole.USER
