import json
from uuid import UUID

from pydantic import JsonValue

from repairpilot.domain.enums import ToolCallStatus
from repairpilot.domain.errors import ErrorCode
from repairpilot.domain.tooling import Observation
from repairpilot.runtime.context_compactor import ContextCompactor
from repairpilot.runtime.context_models import ContextSummary, ContextToolRecord
from repairpilot.runtime.context_policy import ContextCompactionConfig
from tests.support.factories import make_run


def record(
    index: int,
    tool_name: str,
    *,
    summary: str,
    structured_data: dict[str, JsonValue] | None = None,
    status: ToolCallStatus = ToolCallStatus.SUCCEEDED,
    error_code: ErrorCode | None = None,
) -> ContextToolRecord:
    return ContextToolRecord(
        tool_call_id=UUID(int=900 + index),
        tool_name=tool_name,
        arguments_digest=f"{index + 1:064x}",
        observation=Observation(
            status=status,
            summary=summary,
            structured_data=structured_data or {},
            error_code=error_code,
        ),
    )


def records() -> tuple[ContextToolRecord, ...]:
    return (
        record(1, "read_file", summary="read calc.py"),
        record(
            2,
            "apply_patch",
            summary="patched calc.py",
            structured_data={
                "changed_paths": ["calc.py"],
                "patch_sha256": "a" * 64,
                "token": "must-not-be-copied",
            },
        ),
        record(
            3,
            "run_tests",
            summary="tests failed: AssertionError: expected 3 but got 4",
            structured_data={
                "command": ["pytest", "-q"],
                "exit_code": 1,
                "timed_out": False,
                "tests_passed": 1,
                "tests_failed": 1,
                "stdout_artifact_id": str(UUID(int=999)),
            },
        ),
        record(
            4,
            "run_tests",
            summary="tests denied",
            status=ToolCallStatus.DENIED,
            error_code=ErrorCode.TOOL_DENIED,
        ),
    )


def test_summary_is_deterministic_for_same_inputs() -> None:
    compactor = ContextCompactor(ContextCompactionConfig())
    first = compactor.compact(make_run(), records())
    second = compactor.compact(make_run(), records())
    assert first == second


def test_summary_keeps_task_test_command_status_and_budget() -> None:
    summary = ContextCompactor(ContextCompactionConfig()).compact(make_run(), records())
    payload = json.loads(summary.summary.text)

    assert payload["task"] == "fix the failing null check"
    assert payload["repo_ref"] == "fixture-null-guard"
    assert payload["test_command"] == ["pytest", "-q"]
    assert payload["run_status"] == "CREATED"
    assert payload["remaining_max_input_tokens"] > 0


def test_summary_keeps_last_test_result_and_artifact_ids() -> None:
    summary = ContextCompactor(ContextCompactionConfig()).compact(make_run(), records())
    payload = json.loads(summary.summary.text)

    assert payload["last_test"]["exit_code"] == 1
    assert payload["last_test"]["tests_failed"] == 1
    assert payload["last_test"]["stdout_artifact_id"] == str(UUID(int=999))
    assert "AssertionError" in payload["last_test"]["failure_summary"]


def test_summary_keeps_changed_paths_patch_hash_and_errors() -> None:
    summary = ContextCompactor(ContextCompactionConfig()).compact(make_run(), records())
    payload = json.loads(summary.summary.text)

    assert payload["modified_files"] == ["calc.py"]
    assert payload["patch_sha256"] == ["a" * 64]
    assert payload["errors"][0]["tool_name"] == "run_tests"
    assert payload["errors"][0]["error_code"] == "TOOL_DENIED"


def test_summary_keeps_tool_call_id_name_and_digest_correspondence() -> None:
    summary = ContextCompactor(ContextCompactionConfig()).compact(make_run(), records())
    payload = json.loads(summary.summary.text)

    assert payload["tool_calls"][0]["tool_call_id"] == str(UUID(int=901))
    assert payload["tool_calls"][0]["tool_name"] == "read_file"
    assert len(payload["tool_calls"][0]["arguments_digest"]) == 64


def test_summary_does_not_copy_unlisted_structured_fields() -> None:
    summary = ContextCompactor(ContextCompactionConfig()).compact(make_run(), records())
    assert "must-not-be-copied" not in summary.summary.text


def test_summary_does_not_include_secret_environment_or_absolute_paths() -> None:
    sensitive = (
        record(
            5,
            "run_tests",
            summary="TOKEN=sk-secret Authorization: Bearer abc C:\\Users\\owner\\secret.py",
        ),
    )
    summary = ContextCompactor(ContextCompactionConfig()).compact(make_run(), sensitive)

    assert "sk-secret" not in summary.summary.text
    assert "Bearer abc" not in summary.summary.text
    assert "C:\\\\Users" not in summary.summary.text
    assert "[local-path]" in summary.summary.text


def test_summary_merges_previous_summary_without_exceeding_limit() -> None:
    previous = ContextSummary(
        text='{"attempt":"read then patch then test"}',
        source_observation_count=3,
        estimated_input_tokens=10,
    )
    compactor = ContextCompactor(ContextCompactionConfig(max_summary_chars=800))
    summary = compactor.compact(make_run(), records(), previous_summary=previous)
    payload = json.loads(summary.summary.text)

    assert len(summary.summary.text) <= 800
    assert "previous_summary" in payload
