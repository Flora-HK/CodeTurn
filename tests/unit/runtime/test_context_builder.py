from uuid import UUID

import pytest

from repairpilot.domain.enums import MessageRole, ToolCallStatus
from repairpilot.domain.tooling import Observation
from repairpilot.runtime.context_builder import ContextBuilder
from repairpilot.runtime.context_models import ContextSummary, ContextToolRecord
from tests.support.factories import make_run


def record(index: int, summary: str | None = None) -> ContextToolRecord:
    return ContextToolRecord(
        tool_call_id=UUID(int=1_000 + index),
        tool_name="read_file",
        arguments_digest=f"{index + 1:064x}",
        observation=Observation(
            status=ToolCallStatus.SUCCEEDED,
            summary=summary or f"result {index}",
            structured_data={"index": index},
        ),
    )


def test_context_is_stable_and_keeps_record_order() -> None:
    request = ContextBuilder().build(
        make_run(),
        None,
        (record(1), record(2)),
        remaining_output_tokens=500,
    )
    assert request.messages[0].role is MessageRole.SYSTEM
    assert request.messages[1].role is MessageRole.USER
    assert request.messages[1].content.index("result 1") < request.messages[1].content.index(
        "result 2"
    )
    assert request.temperature == 0.0
    assert request.max_output_tokens == 500
    system = request.messages[0].content
    assert "TOOL_CALL" in system
    assert "FINISH" in system
    assert "apply_patch" in system
    assert "run_tests" in system


def test_context_builder_uses_configured_temperature() -> None:
    request = ContextBuilder(temperature=0.3).build(
        make_run(),
        None,
        (),
        remaining_output_tokens=100,
    )

    assert request.temperature == 0.3


def test_context_contains_summary_before_recent_records() -> None:
    summary = ContextSummary(
        text='{"attempt":"earlier observations"}',
        source_observation_count=12,
        estimated_input_tokens=8,
    )
    request = ContextBuilder().build(
        make_run(),
        summary,
        (record(1),),
        remaining_output_tokens=500,
    )
    content = request.messages[1].content
    assert content.index(summary.text) < content.index("result 1")


def test_recent_records_keep_call_id_and_tool_name() -> None:
    item = record(7)
    request = ContextBuilder().build(
        make_run(),
        None,
        (item,),
        remaining_output_tokens=500,
    )
    content = request.messages[1].content
    assert str(item.tool_call_id) in content
    assert '"tool_name":"read_file"' in content


def test_context_keeps_only_recent_records() -> None:
    request = ContextBuilder().build(
        make_run(),
        None,
        tuple(record(index) for index in range(25)),
        remaining_output_tokens=500,
    )
    content = request.messages[1].content
    assert "result 0" not in content
    assert "result 24" in content


def test_context_never_exceeds_character_budget() -> None:
    records = tuple(record(index, "x" * 8_000) for index in range(5))
    request = ContextBuilder().build(
        make_run(),
        None,
        records,
        remaining_output_tokens=500,
    )
    total = sum(len(message.content) for message in request.messages)
    assert total <= 24_000


def test_context_rejects_non_positive_output_budget() -> None:
    with pytest.raises(ValueError):
        ContextBuilder().build(
            make_run(),
            None,
            (),
            remaining_output_tokens=0,
        )
