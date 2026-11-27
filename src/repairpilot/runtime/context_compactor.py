import json
from typing import Any

from repairpilot.domain.enums import ToolCallStatus
from repairpilot.domain.run import AgentRun
from repairpilot.observability.redaction import redact_context_text
from repairpilot.runtime.context_models import (
    CompactionDraft,
    ContextSummary,
    ContextToolRecord,
)
from repairpilot.runtime.context_policy import ContextCompactionConfig
from repairpilot.runtime.token_estimator import TokenEstimator


class ContextCompactor:
    def __init__(self, config: ContextCompactionConfig) -> None:
        self._config = config
        self._estimator = TokenEstimator()

    def compact(
        self,
        run: AgentRun,
        records: tuple[ContextToolRecord, ...],
        previous_summary: ContextSummary | None = None,
    ) -> CompactionDraft:
        last_test = self._last_test(records)
        modified_files = sorted(
            {
                str(path)
                for record in records
                if record.tool_name == "apply_patch"
                for path in self._structured_sequence(record, "changed_paths")
            }
        )
        patch_hashes = sorted(
            {
                str(digest)
                for record in records
                if record.tool_name == "apply_patch"
                for digest in self._structured_values(record, "patch_sha256")
            }
        )
        errors = [
            {
                "tool_call_id": str(record.tool_call_id),
                "tool_name": record.tool_name,
                "error_code": record.observation.error_code.value
                if record.observation.error_code
                else None,
            }
            for record in records
            if record.observation.status in {ToolCallStatus.FAILED, ToolCallStatus.DENIED}
            or record.observation.error_code is not None
        ]
        tool_calls = [
            {
                "tool_call_id": str(record.tool_call_id),
                "tool_name": record.tool_name,
                "arguments_digest": record.arguments_digest,
                "status": record.observation.status.value,
                "summary": redact_context_text(record.observation.summary)[:500],
                "error_code": record.observation.error_code.value
                if record.observation.error_code
                else None,
            }
            for record in records[-20:]
        ]
        payload: dict[str, Any] = {
            "task": redact_context_text(run.spec.task),
            "repo_ref": redact_context_text(run.spec.repo_ref),
            "test_command": [redact_context_text(argument) for argument in run.spec.test_command],
            "run_status": run.status.value,
            "current_step": run.current_step,
            "tool_call_count": run.tool_call_count,
            "remaining_max_input_tokens": max(
                run.budget.max_input_tokens - run.budget_usage.input_tokens,
                0,
            ),
            "source_observation_count": len(records),
            "tool_calls": tool_calls,
            "errors": errors[-20:],
            "last_test": last_test,
            "modified_files": modified_files,
            "patch_sha256": patch_hashes,
            "previous_summary": previous_summary.text if previous_summary else None,
            "next_hint": self._next_hint(last_test, modified_files, errors),
        }
        text = self._fit_payload(payload)
        summary = ContextSummary(
            text=text,
            source_observation_count=len(records),
            estimated_input_tokens=self._estimator.estimate_text(text),
        )
        return CompactionDraft(summary=summary)

    def _fit_payload(self, payload: dict[str, Any]) -> str:
        encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        while len(encoded) > self._config.max_summary_chars:
            previous = payload.get("previous_summary")
            if isinstance(previous, str) and previous:
                payload["previous_summary"] = previous[: max(len(previous) // 2, 0)]
            elif payload.get("tool_calls"):
                payload["tool_calls"].pop(0)
            elif payload.get("errors"):
                payload["errors"].pop(0)
            elif isinstance(payload.get("last_test"), dict) and payload["last_test"].get(
                "failure_summary"
            ):
                failure = str(payload["last_test"]["failure_summary"])
                payload["last_test"]["failure_summary"] = failure[: max(len(failure) // 2, 0)]
            else:
                raise ValueError("context summary cannot fit configured limit")
            encoded = json.dumps(
                payload,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            )
        return encoded

    def _last_test(self, records: tuple[ContextToolRecord, ...]) -> dict[str, Any] | None:
        for record in reversed(records):
            if record.tool_name != "run_tests":
                continue
            data = record.observation.structured_data
            if "exit_code" not in data:
                continue
            return {
                "exit_code": data.get("exit_code"),
                "timed_out": data.get("timed_out"),
                "tests_passed": data.get("tests_passed"),
                "tests_failed": data.get("tests_failed"),
                "stdout_artifact_id": str(data["stdout_artifact_id"])
                if data.get("stdout_artifact_id") is not None
                else None,
                "stderr_artifact_id": str(data["stderr_artifact_id"])
                if data.get("stderr_artifact_id") is not None
                else None,
                "failure_summary": redact_context_text(record.observation.summary)[:1_000],
            }
        return None

    def _structured_sequence(
        self,
        record: ContextToolRecord,
        key: str,
    ) -> tuple[object, ...]:
        value = record.observation.structured_data.get(key)
        return tuple(value) if isinstance(value, (list, tuple)) else ()

    def _structured_values(
        self,
        record: ContextToolRecord,
        key: str,
    ) -> tuple[object, ...]:
        value = record.observation.structured_data.get(key)
        if isinstance(value, (list, tuple)):
            return tuple(value)
        return () if value is None else (value,)

    def _next_hint(
        self,
        last_test: dict[str, Any] | None,
        modified_files: list[str],
        errors: list[dict[str, Any]],
    ) -> str:
        if last_test is not None and last_test.get("exit_code") not in {None, 0}:
            return "Repair the failing tests, then rerun the declared test command."
        if errors:
            return "Resolve the latest tool error before continuing."
        if modified_files:
            return "Inspect the latest diff and rerun tests."
        return "Inspect relevant code, apply a minimal fix, then run tests."
