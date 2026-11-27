from datetime import UTC, datetime
from uuid import UUID

import pytest

from repairpilot.domain.enums import ToolCallStatus
from repairpilot.domain.tooling import Observation
from repairpilot.runtime.context_models import ContextSummary, ContextToolRecord

NOW = datetime(2026, 11, 27, 12, tzinfo=UTC)
CALL_ID = UUID("00000000-0000-4000-8000-000000000701")
DIGEST = "a" * 64


def observation() -> Observation:
    return Observation(
        status=ToolCallStatus.SUCCEEDED,
        summary="read source",
        duration_ms=1,
    )


def test_context_tool_record_preserves_call_identity() -> None:
    record = ContextToolRecord(
        tool_call_id=CALL_ID,
        tool_name="read_file",
        arguments_digest=DIGEST,
        observation=observation(),
    )

    assert record.tool_call_id == CALL_ID
    assert record.tool_name == "read_file"
    assert record.arguments_digest == DIGEST
    assert record.observation.summary == "read source"


def test_context_summary_rejects_empty_or_oversize_text() -> None:
    with pytest.raises(ValueError):
        ContextSummary(text="", source_observation_count=0, estimated_input_tokens=0)
    with pytest.raises(ValueError):
        ContextSummary(
            text="x" * 8_001,
            source_observation_count=1,
            estimated_input_tokens=2_001,
        )


def test_context_summary_rejects_negative_counts() -> None:
    with pytest.raises(ValueError):
        ContextSummary(text="summary", source_observation_count=-1, estimated_input_tokens=1)
    with pytest.raises(ValueError):
        ContextSummary(text="summary", source_observation_count=1, estimated_input_tokens=-1)


def test_context_tool_record_rejects_invalid_digest() -> None:
    with pytest.raises(ValueError):
        ContextToolRecord(
            tool_call_id=CALL_ID,
            tool_name="read_file",
            arguments_digest="short",
            observation=observation(),
        )
