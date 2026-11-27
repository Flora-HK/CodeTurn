from datetime import UTC, datetime
from uuid import UUID

import pytest
from pydantic import ValidationError

from repairpilot.domain.artifacts import ArtifactRef
from repairpilot.domain.enums import ArtifactKind, ToolCallStatus
from repairpilot.domain.tooling import (
    CommandResult,
    Observation,
    ToolCall,
    arguments_digest,
)


def test_artifact_sha256_must_be_lowercase_hex() -> None:
    with pytest.raises(ValidationError):
        ArtifactRef(
            artifact_id=UUID("00000000-0000-4000-8000-000000000002"),
            run_id=UUID("00000000-0000-4000-8000-000000000001"),
            kind=ArtifactKind.TEST_LOG,
            media_type="text/plain",
            size_bytes=10,
            sha256="NOT-A-SHA",
            storage_ref="artifacts/one",
            created_at=datetime(2026, 11, 27, tzinfo=UTC),
        )


def test_arguments_digest_is_order_independent() -> None:
    first = arguments_digest({"b": 2, "a": 1})
    second = arguments_digest({"a": 1, "b": 2})
    assert first == second
    assert len(first) == 64


def test_observation_has_bounded_structured_result() -> None:
    observation = Observation(
        status=ToolCallStatus.SUCCEEDED,
        summary="2 tests passed",
        structured_data={"passed": 2},
    )
    assert observation.truncated is False


def test_tool_call_finish_cannot_precede_start() -> None:
    earlier = datetime(2026, 11, 27, 12, tzinfo=UTC)
    later = datetime(2026, 11, 27, 13, tzinfo=UTC)
    with pytest.raises(ValidationError):
        ToolCall(
            tool_call_id=UUID("00000000-0000-4000-8000-000000000003"),
            tool_name="run_tests",
            arguments_digest="0" * 64,
            status=ToolCallStatus.SUCCEEDED,
            started_at=later,
            finished_at=earlier,
        )


def test_command_result_is_parameterized_output_summary() -> None:
    result = CommandResult(
        exit_code=1,
        timed_out=False,
        duration_ms=120,
        stdout_summary="1 failed",
    )
    assert result.exit_code == 1
