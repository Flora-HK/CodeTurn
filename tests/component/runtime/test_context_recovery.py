from uuid import UUID

from pydantic import JsonValue

from repairpilot.domain.enums import ToolCallStatus
from repairpilot.domain.errors import ErrorCode
from repairpilot.domain.tooling import Observation
from repairpilot.runtime.context_builder import ContextBuilder
from repairpilot.runtime.context_compactor import ContextCompactor
from repairpilot.runtime.context_models import ContextToolRecord
from repairpilot.runtime.context_policy import ContextCompactionConfig
from tests.support.factories import make_run


def record(
    index: int,
    tool_name: str,
    summary: str,
    structured_data: dict[str, JsonValue],
    *,
    status: ToolCallStatus = ToolCallStatus.SUCCEEDED,
    error_code: ErrorCode | None = None,
) -> ContextToolRecord:
    return ContextToolRecord(
        tool_call_id=UUID(int=1_200 + index),
        tool_name=tool_name,
        arguments_digest=f"{index + 1:064x}",
        observation=Observation(
            status=status,
            summary=summary,
            structured_data=structured_data,
            error_code=error_code,
        ),
    )


def test_compacted_context_keeps_recovery_requirements() -> None:
    records = (
        record(
            1,
            "apply_patch",
            "patched calculator",
            {
                "changed_paths": ["calc.py"],
                "patch_sha256": "b" * 64,
            },
        ),
        record(
            2,
            "run_tests",
            "failure: AssertionError: expected 3 but got 4",
            {
                "command": ["python", "-m", "pytest", "-q"],
                "exit_code": 1,
                "timed_out": False,
                "tests_passed": 1,
                "tests_failed": 1,
                "stdout_artifact_id": str(UUID(int=1_299)),
            },
        ),
        record(
            3,
            "git_diff",
            "permission denied",
            {},
            status=ToolCallStatus.DENIED,
            error_code=ErrorCode.TOOL_DENIED,
        ),
    )
    run = make_run()
    draft = ContextCompactor(ContextCompactionConfig()).compact(run, records)
    request = ContextBuilder().build(
        run,
        draft.summary,
        records[-2:],
        remaining_output_tokens=1_000,
    )
    content = request.messages[-1].content

    assert "fix the failing null check" in content
    assert '["pytest", "-q"]' in content
    assert "AssertionError: expected 3 but got 4" in content
    assert '"modified_files":["calc.py"]' in content
    assert f'"patch_sha256":["{"b" * 64}"]' in content
    assert '"error_code":"TOOL_DENIED"' in content
    assert '"next_hint"' in content
    assert str(UUID(int=1_201)) in content
    assert str(UUID(int=1_202)) in content
    assert "sk-" not in content


def test_compacted_context_does_not_claim_unavailable_user_plan() -> None:
    run = make_run()
    draft = ContextCompactor(ContextCompactionConfig()).compact(run, ())
    content = draft.summary.text

    assert '"task":"fix the failing null check"' in content
    assert '"completed":' not in content
