import pytest
from pydantic import ValidationError

from codeturn.domain.model import (
    ModelMessage,
    ModelResponse,
    PromptRole,
    TextBlock,
    ToolCallBlock,
)
from codeturn.domain.model_protocol import normalize_model_response


def test_tool_message_requires_matching_tool_call_id() -> None:
    with pytest.raises(ValidationError, match="tool_call_id"):
        ModelMessage(
            role=PromptRole.TOOL,
            content="tool output",
        )


def test_assistant_tool_call_message_can_have_empty_text() -> None:
    message = ModelMessage(
        role=PromptRole.ASSISTANT,
        content=None,
        tool_calls=(
            ToolCallBlock(
                provider_call_id="call-1",
                tool_name="list_files",
                arguments={"path": "."},
            ),
        ),
    )

    assert message.content is None
    assert message.tool_calls[0].provider_call_id == "call-1"


def test_legacy_text_content_is_exposed_as_a_text_block() -> None:
    response = ModelResponse(
        content="plain answer",
        input_tokens=1,
        output_tokens=1,
    )

    assert response.blocks == (TextBlock(text="plain answer"),)
    assert response.text == "plain answer"


def test_duplicate_provider_tool_call_ids_are_rejected() -> None:
    with pytest.raises(ValidationError, match="provider_call_id"):
        ModelResponse(
            blocks=(
                ToolCallBlock(
                    provider_call_id="duplicate",
                    tool_name="list_files",
                    arguments={},
                ),
                ToolCallBlock(
                    provider_call_id="duplicate",
                    tool_name="read_file",
                    arguments={"path": "README.md"},
                ),
            ),
            input_tokens=1,
            output_tokens=1,
        )


def test_legacy_tool_decision_is_normalized_to_native_tool_call() -> None:
    legacy = ModelResponse(
        content=(
            '{"type":"CALL_TOOL","schema_version":"codeturn-v1",'
            '"tool_name":"list_files","arguments":{"path":"."},'
            '"reason":"Inspect"}'
        ),
        input_tokens=1,
        output_tokens=1,
    )

    normalized = normalize_model_response(legacy)

    assert normalized.text == ""
    assert len(normalized.tool_calls) == 1
    assert normalized.tool_calls[0].provider_call_id.startswith("legacy-")
    assert normalized.tool_calls[0].tool_name == "list_files"
    assert normalized.tool_calls[0].arguments == {"path": "."}


def test_legacy_response_decision_is_normalized_to_text() -> None:
    legacy = ModelResponse(
        content=(
            '{"type":"RESPOND","schema_version":"codeturn-v1",'
            '"content":"Readable answer"}'
        ),
        input_tokens=1,
        output_tokens=1,
    )

    normalized = normalize_model_response(legacy)

    assert normalized.text == "Readable answer"
    assert normalized.tool_calls == ()
