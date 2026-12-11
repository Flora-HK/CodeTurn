import re

from codeturn.adapters.sandbox.policy import TestCommandPolicy
from codeturn.domain.base import DomainModel
from codeturn.domain.tooling import ToolExecutionScope
from codeturn.ports.sandbox import SandboxProvider
from codeturn.runtime.tools.schemas import RunTestsArguments, RunTestsResult

_PASSED = re.compile(r"(\d+) passed")
_FAILED = re.compile(r"(\d+) failed")
_ERRORS = re.compile(r"(\d+) errors?")
_FAILED_TEST = re.compile(r"^FAILED\s+(.+?)(?:\s+-\s+.*)?$", re.MULTILINE)


class WorkspaceTestHandlers:
    def __init__(
        self,
        *,
        sandbox: SandboxProvider,
        policy: TestCommandPolicy,
    ) -> None:
        self._sandbox = sandbox
        self._policy = policy

    async def run_tests(
        self,
        arguments: DomainModel,
        scope: ToolExecutionScope,
    ) -> RunTestsResult:
        if not isinstance(arguments, RunTestsArguments) or scope.workspace_ref is None:
            raise TypeError("run_tests arguments are invalid")
        command = self._policy.resolve(scope, arguments.targets)
        result = await self._sandbox.execute(
            scope.workspace_ref,
            session_id=scope.session_id,
            turn_id=scope.turn_id,
            tool_call_id=scope.tool_call_id,
            command=command,
            timeout_seconds=arguments.timeout_seconds,
            max_output_bytes=262_144,
        )
        output = f"{result.stdout_summary}\n{result.stderr_summary}"
        artifact_ids = tuple(
            item
            for item in (result.stdout_artifact_id, result.stderr_artifact_id)
            if item is not None
        )
        return RunTestsResult(
            summary=f"tests completed with exit code {result.exit_code}",
            command=command,
            exit_code=result.exit_code,
            timed_out=False,
            tests_passed=_count(_PASSED, output),
            tests_failed=_count(_FAILED, output) + _count(_ERRORS, output),
            failed_tests=tuple(
                match.strip() for match in _FAILED_TEST.findall(output)
            ),
            stdout_summary=result.stdout_summary,
            stderr_summary=result.stderr_summary,
            truncated=result.truncated,
            duration_ms=result.duration_ms,
            artifact_ids=artifact_ids,
            made_progress=True,
        )


def _count(pattern: re.Pattern[str], value: str) -> int:
    matches = pattern.findall(value)
    return int(matches[-1]) if matches else 0
