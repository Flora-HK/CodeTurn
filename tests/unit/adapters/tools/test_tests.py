import asyncio
from uuid import UUID

from repairpilot.adapters.sandbox.policy import TestCommandPolicy
from repairpilot.adapters.tools.tests import WorkspaceTestHandlers
from repairpilot.domain.tooling import CommandResult
from repairpilot.domain.workspace import WorkspaceRef
from repairpilot.runtime.tools.schemas import RunTestsArguments, RunTestsResult
from tests.support.factories import make_run

STDOUT_ID = UUID("00000000-0000-4000-8000-000000000501")
STDERR_ID = UUID("00000000-0000-4000-8000-000000000502")


class FakeSandbox:
    def __init__(self, result: CommandResult) -> None:
        self.result = result
        self.calls: list[tuple[WorkspaceRef, UUID, tuple[str, ...], int, int]] = []

    async def execute(
        self,
        workspace: WorkspaceRef,
        run_id: UUID,
        command: tuple[str, ...],
        *,
        timeout_seconds: int,
        max_output_bytes: int,
    ) -> CommandResult:
        self.calls.append((workspace, run_id, command, timeout_seconds, max_output_bytes))
        return self.result


def test_run_tests_uses_policy_command_and_returns_exit_code() -> None:
    sandbox = FakeSandbox(
        CommandResult(
            exit_code=0,
            timed_out=False,
            duration_ms=12,
            stdout_summary="2 passed, 1 warning in 0.10s",
            stderr_summary="",
            stdout_artifact_id=STDOUT_ID,
            stderr_artifact_id=STDERR_ID,
        )
    )
    handlers = WorkspaceTestHandlers(
        sandbox=sandbox,
        policy=TestCommandPolicy(),
    )
    run = make_run()

    result = asyncio.run(
        handlers.run_tests(
            RunTestsArguments(
                targets=("tests/test_value.py",),
                timeout_seconds=20,
            ),
            run,
        )
    )

    assert isinstance(result, RunTestsResult)
    assert sandbox.calls[0][1] == run.id
    assert sandbox.calls[0][2] == ("pytest", "-q", "tests/test_value.py")
    assert sandbox.calls[0][3] == 20
    assert result.command == ("pytest", "-q", "tests/test_value.py")
    assert result.exit_code == 0
    assert result.tests_passed == 2
    assert result.tests_failed == 0
    assert result.stdout_artifact_id == STDOUT_ID
    assert result.stderr_artifact_id == STDERR_ID
    assert result.made_progress is True


def test_run_tests_returns_failed_count_without_hiding_failure() -> None:
    sandbox = FakeSandbox(
        CommandResult(
            exit_code=1,
            timed_out=False,
            duration_ms=20,
            stdout_summary="1 failed, 2 passed in 0.20s",
            stderr_summary="",
        )
    )
    handlers = WorkspaceTestHandlers(
        sandbox=sandbox,
        policy=TestCommandPolicy(),
    )

    result = asyncio.run(handlers.run_tests(RunTestsArguments(), make_run()))

    assert result.exit_code == 1
    assert result.tests_passed == 2
    assert result.tests_failed == 1
    assert result.made_progress is True


def test_run_tests_summary_keeps_bounded_failure_excerpt() -> None:
    failure = "E   AssertionError: expected 3 but got 4\nFAILED test_calc.py::test_add"
    sandbox = FakeSandbox(
        CommandResult(
            exit_code=1,
            timed_out=False,
            duration_ms=20,
            stdout_summary=f"1 failed, 1 passed in 0.20s\n{failure}",
        )
    )
    handlers = WorkspaceTestHandlers(
        sandbox=sandbox,
        policy=TestCommandPolicy(),
    )

    result = asyncio.run(handlers.run_tests(RunTestsArguments(), make_run()))

    assert "AssertionError: expected 3 but got 4" in result.summary
    assert len(result.summary) <= 2_000


def test_run_tests_failure_excerpt_redacts_common_secret_assignments() -> None:
    sandbox = FakeSandbox(
        CommandResult(
            exit_code=1,
            timed_out=False,
            duration_ms=20,
            stderr_summary="AssertionError: TOKEN=sk-private Authorization: Bearer abc123",
        )
    )
    handlers = WorkspaceTestHandlers(
        sandbox=sandbox,
        policy=TestCommandPolicy(),
    )

    result = asyncio.run(handlers.run_tests(RunTestsArguments(), make_run()))

    assert "sk-private" not in result.summary
    assert "abc123" not in result.summary
    assert "[redacted]" in result.summary
