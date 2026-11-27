import re

from repairpilot.adapters.sandbox.policy import TestCommandPolicy
from repairpilot.domain.base import DomainModel
from repairpilot.domain.errors import ToolTimeout
from repairpilot.domain.run import AgentRun
from repairpilot.observability.redaction import redact_context_text
from repairpilot.ports.sandbox import SandboxProvider
from repairpilot.runtime.tools.schemas import RunTestsArguments, RunTestsResult

_PASSED = re.compile(r"(\d+) passed")
_FAILED = re.compile(r"(\d+) failed")
_ERRORS = re.compile(r"(\d+) errors?")
_FAILURE_LINE = re.compile(r"(?i)(assert|error|failed|exception)")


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
        run: AgentRun,
    ) -> RunTestsResult:
        if not isinstance(arguments, RunTestsArguments):
            raise TypeError("run_tests arguments are invalid")
        command = self._policy.resolve(run, arguments.targets)
        result = await self._sandbox.execute(
            run.workspace_ref,
            run.id,
            command,
            timeout_seconds=arguments.timeout_seconds,
            max_output_bytes=262_144,
        )
        if result.timed_out:
            raise ToolTimeout("test command timed out")
        summary = f"{result.stdout_summary}\n{result.stderr_summary}"
        passed = _count(_PASSED, summary)
        failed = _count(_FAILED, summary) + _count(_ERRORS, summary)
        base_summary = f"tests completed with exit code {result.exit_code}"
        failure_summary = _failure_summary(result.stdout_summary, result.stderr_summary)
        summary = (
            f"{base_summary}; failure: {failure_summary}"
            if result.exit_code != 0 and failure_summary
            else base_summary
        )
        return RunTestsResult(
            summary=summary[:2_000],
            command=command,
            exit_code=result.exit_code,
            timed_out=False,
            tests_passed=passed,
            tests_failed=failed,
            stdout_artifact_id=result.stdout_artifact_id,
            stderr_artifact_id=result.stderr_artifact_id,
            truncated=result.truncated,
            duration_ms=result.duration_ms,
            made_progress=True,
        )


def _count(pattern: re.Pattern[str], value: str) -> int:
    matches = pattern.findall(value)
    return int(matches[-1]) if matches else 0


def _failure_summary(stdout: str, stderr: str) -> str:
    lines = tuple(
        line.strip() for source in (stderr, stdout) for line in source.splitlines() if line.strip()
    )
    if not lines:
        return ""
    selected = next(
        (line for line in reversed(lines) if re.search(r"(?i)(assert|error|exception)", line)),
        next(
            (line for line in reversed(lines) if _FAILURE_LINE.search(line)),
            lines[-1],
        ),
    )
    return redact_context_text(selected)[:1_000]
