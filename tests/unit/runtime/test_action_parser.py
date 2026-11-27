import pytest

from repairpilot.domain.actions import FinishAction, ToolCallAction
from repairpilot.domain.errors import ErrorCode
from repairpilot.domain.model import ModelResponse
from repairpilot.runtime.action_parser import ActionParseError, ActionParser


def response(content: str) -> ModelResponse:
    return ModelResponse(content=content, input_tokens=1, output_tokens=1)


def test_parser_accepts_finish_action() -> None:
    action = ActionParser().parse(
        response(
            '{"type":"FINISH","schema_version":"agent-protocol-v1",'
            '"summary":"done","expected_status":"COMPLETED"}'
        )
    )
    assert isinstance(action, FinishAction)


def test_parser_accepts_tool_call_action() -> None:
    action = ActionParser().parse(
        response(
            '{"type":"TOOL_CALL","schema_version":"agent-protocol-v1",'
            '"tool_name":"read_file","arguments":{"path":"a.py"},'
            '"reason":"inspect"}'
        )
    )
    assert isinstance(action, ToolCallAction)


@pytest.mark.parametrize(
    "content",
    [
        "not json",
        '```json\n{"type":"FINISH"}\n```',
        '{"type":"FINISH","extra":true}',
        "[]",
    ],
)
def test_parser_rejects_non_contract_output(content: str) -> None:
    with pytest.raises(ActionParseError) as caught:
        ActionParser().parse(response(content))
    assert caught.value.code is ErrorCode.ACTION_INVALID
