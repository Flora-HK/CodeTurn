import json

from repairpilot.domain.enums import MessageRole
from repairpilot.domain.model import ModelMessage, ModelRequest
from repairpilot.domain.run import AgentRun
from repairpilot.runtime.context_models import ContextSummary, ContextToolRecord

MAX_CONTEXT_RECORDS = 20
MAX_CONTEXT_CHARACTERS = 24_000

SYSTEM_INSTRUCTION = (
    "You are RepairPilot's coding agent. Return exactly one JSON object for one "
    "agent-protocol-v1 action. Never return Markdown, prose, a plan, or invented "
    "actions. The first character must be { and the top-level key must be type. "
    "Do not use keys named action, args, or command. Use one of these forms:\n"
    'TOOL_CALL: {"type":"TOOL_CALL","schema_version":"agent-protocol-v1",'
    '"tool_name":"<tool>","arguments":{...},"reason":"<short reason>"}\n'
    'FINISH: {"type":"FINISH","schema_version":"agent-protocol-v1",'
    '"summary":"<verified result>","expected_status":"COMPLETED"}\n'
    'REQUEST_APPROVAL: {"type":"REQUEST_APPROVAL",'
    '"schema_version":"agent-protocol-v1","tool_name":"<tool>",'
    '"arguments":{...},"reason":"<short reason>"}\n'
    "Concrete first-step example: "
    '{"type":"TOOL_CALL","schema_version":"agent-protocol-v1",'
    '"tool_name":"list_files","arguments":{"path":".","recursive":true},'
    '"reason":"Inspect repository structure"}\n'
    "Available tools:\n"
    "- list_files {path?, recursive?, include_hidden?, max_entries?}\n"
    "- search_code {query, path?, glob?, case_sensitive?, max_results?}\n"
    "- read_file {path, start_line?, end_line}\n"
    "- apply_patch {unified_diff} (required before verifying a code fix)\n"
    "- run_tests {targets?, timeout_seconds?} (run after applying a patch)\n"
    "- git_diff {paths?, context_lines?, include_untracked?}\n"
    "Inspect relevant files before patching. After a patch, run the configured tests. "
    "Use FINISH only after successful test evidence; otherwise continue fixing."
)


class ContextBuilder:
    def __init__(self, *, temperature: float | None = 0.0) -> None:
        self._temperature = temperature

    def build(
        self,
        run: AgentRun,
        summary: ContextSummary | None,
        records: tuple[ContextToolRecord, ...],
        *,
        remaining_output_tokens: int,
    ) -> ModelRequest:
        if remaining_output_tokens <= 0:
            raise ValueError("remaining_output_tokens must be positive")

        task_content = "\n".join(
            [
                f"Task: {run.spec.task}",
                f"Repository: {run.spec.repo_ref}",
                f"Test command: {json.dumps(run.spec.test_command)}",
                f"Current context summary: {summary.text if summary else 'none'}",
                "Recent tool records:",
            ]
        )
        user_budget = MAX_CONTEXT_CHARACTERS - len(SYSTEM_INSTRUCTION)
        if len(task_content) > user_budget:
            task_content = task_content[: max(user_budget - 12, 0)] + "[truncated]"
        remaining = max(user_budget - len(task_content), 0)

        blocks: list[str] = []
        used = 0
        for item in reversed(records[-MAX_CONTEXT_RECORDS:]):
            block = json.dumps(
                {
                    "tool_call_id": str(item.tool_call_id),
                    "tool_name": item.tool_name,
                    "arguments_digest": item.arguments_digest,
                    "status": item.observation.status.value,
                    "summary": item.observation.summary,
                    "structured_data": item.observation.structured_data,
                    "artifact_refs": [
                        str(artifact_id) for artifact_id in item.observation.artifact_refs
                    ],
                    "truncated": item.observation.truncated,
                    "error_code": item.observation.error_code.value
                    if item.observation.error_code
                    else None,
                },
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            )
            cost = len(block) + 1
            if used + cost > remaining:
                continue
            blocks.insert(0, block)
            used += cost

        observation_text = "\n".join(blocks)
        return ModelRequest(
            messages=(
                ModelMessage(role=MessageRole.SYSTEM, content=SYSTEM_INSTRUCTION),
                ModelMessage(
                    role=MessageRole.USER,
                    content=f"{task_content}\n{observation_text}",
                ),
            ),
            max_output_tokens=remaining_output_tokens,
            temperature=self._temperature,
        )
