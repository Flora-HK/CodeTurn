import pytest
from pydantic import ValidationError

from repairpilot.domain.actions import ActionAdapter, FinishAction, ToolCallAction


def test_action_discriminator_parses_finish() -> None:
    action = ActionAdapter.validate_python(
        {
            "type": "FINISH",
            "schema_version": "agent-protocol-v1",
            "summary": "tests pass",
            "expected_status": "COMPLETED",
        }
    )
    assert isinstance(action, FinishAction)


def test_tool_call_requires_bounded_json_arguments() -> None:
    action = ToolCallAction(
        tool_name="read_file",
        arguments={"path": "src/example.py"},
        reason="inspect failing implementation",
    )
    assert action.arguments == {"path": "src/example.py"}


def test_unknown_action_type_is_rejected() -> None:
    with pytest.raises(ValidationError):
        ActionAdapter.validate_python({"type": "SHELL"})


def test_finish_only_accepts_completed_status() -> None:
    with pytest.raises(ValidationError):
        FinishAction.model_validate(
            {
                "summary": "done",
                "expected_status": "FAILED",
            }
        )
