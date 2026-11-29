import asyncio
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import cast

from pydantic import JsonValue, ValidationError

from codeturn.domain.base import DomainModel
from codeturn.domain.decision import CallToolDecision
from codeturn.domain.enums import PolicyDecision, ToolCallStatus, ToolRisk
from codeturn.domain.errors import DomainError, ErrorCode
from codeturn.domain.tooling import (
    Observation,
    PreparedToolCall,
    ToolExecutionScope,
    arguments_digest,
)
from codeturn.runtime.tools.schemas import (
    GitDiffArguments,
    GitDiffResult,
    ListFilesArguments,
    ListFilesResult,
    ReadFileArguments,
    ReadFileResult,
    SearchCodeArguments,
    SearchCodeResult,
    ToolResultBase,
)

ToolHandler = Callable[[DomainModel, ToolExecutionScope], Awaitable[DomainModel]]


@dataclass(frozen=True, slots=True)
class ToolDefinition:
    name: str
    description: str
    arguments_model: type[DomainModel]
    result_model: type[DomainModel]
    decision: PolicyDecision
    risk: ToolRisk
    timeout_seconds: int
    max_output_bytes: int
    side_effects: bool


DEFAULT_TOOL_DEFINITIONS = (
    ToolDefinition(
        "list_files",
        "List files in the bound repository workspace.",
        ListFilesArguments,
        ListFilesResult,
        PolicyDecision.ALLOW,
        ToolRisk.READ,
        10,
        131_072,
        False,
    ),
    ToolDefinition(
        "search_code",
        "Search text in workspace source files.",
        SearchCodeArguments,
        SearchCodeResult,
        PolicyDecision.ALLOW,
        ToolRisk.READ,
        10,
        131_072,
        False,
    ),
    ToolDefinition(
        "read_file",
        "Read a bounded line range from a workspace file.",
        ReadFileArguments,
        ReadFileResult,
        PolicyDecision.ALLOW,
        ToolRisk.READ,
        10,
        262_144,
        False,
    ),
    ToolDefinition(
        "git_diff",
        "Read the current workspace diff.",
        GitDiffArguments,
        GitDiffResult,
        PolicyDecision.ALLOW,
        ToolRisk.READ,
        10,
        262_144,
        False,
    ),
)


class ToolRuntime:
    def __init__(
        self,
        *,
        handlers: Mapping[str, ToolHandler],
        definitions: tuple[ToolDefinition, ...] = DEFAULT_TOOL_DEFINITIONS,
    ) -> None:
        self._handlers = dict(handlers)
        self._definitions = {definition.name: definition for definition in definitions}

    @property
    def definitions(self) -> tuple[ToolDefinition, ...]:
        return tuple(self._definitions.values())

    def prepare(
        self,
        decision: CallToolDecision,
        scope: ToolExecutionScope,
    ) -> PreparedToolCall:
        _ = scope
        digest = arguments_digest(decision.arguments)
        definition = self._definitions.get(decision.tool_name)
        if definition is None:
            return PreparedToolCall(
                tool_name=decision.tool_name,
                decision=PolicyDecision.DENY,
                risk=ToolRisk.READ,
                arguments_digest=digest,
                reason="tool is not registered",
                error_code=ErrorCode.TOOL_NOT_FOUND,
            )
        try:
            arguments = definition.arguments_model.model_validate(decision.arguments)
        except ValidationError:
            return PreparedToolCall(
                tool_name=decision.tool_name,
                decision=PolicyDecision.DENY,
                risk=definition.risk,
                arguments_digest=digest,
                reason="tool arguments are invalid",
                error_code=ErrorCode.TOOL_ARGUMENT_INVALID,
            )
        return PreparedToolCall(
            tool_name=decision.tool_name,
            decision=definition.decision,
            risk=definition.risk,
            arguments_digest=digest,
            arguments=arguments.model_dump(mode="json"),
            arguments_preview=_preview(arguments),
            reason=decision.reason,
            error_code=(
                ErrorCode.TOOL_DENIED
                if definition.decision is PolicyDecision.DENY
                else None
            ),
        )

    async def execute(
        self,
        prepared: PreparedToolCall,
        scope: ToolExecutionScope,
    ) -> Observation:
        definition = self._definitions.get(prepared.tool_name)
        handler = self._handlers.get(prepared.tool_name)
        if (
            definition is None
            or handler is None
            or prepared.decision is not PolicyDecision.ALLOW
        ):
            return Observation(
                status=ToolCallStatus.DENIED,
                summary=prepared.reason,
                error_code=prepared.error_code or ErrorCode.TOOL_DENIED,
            )
        try:
            arguments = definition.arguments_model.model_validate(prepared.arguments)
            async with asyncio.timeout(definition.timeout_seconds):
                raw_result = await handler(arguments, scope)
            result = definition.result_model.model_validate(raw_result)
        except TimeoutError:
            return Observation(
                status=ToolCallStatus.FAILED,
                summary="tool execution timed out",
                error_code=ErrorCode.TOOL_TIMEOUT,
            )
        except DomainError as exc:
            return Observation(
                status=ToolCallStatus.FAILED,
                summary="tool execution failed",
                error_code=exc.code,
            )
        except Exception:
            return Observation(
                status=ToolCallStatus.FAILED,
                summary="tool execution failed",
                error_code=ErrorCode.TOOL_EXECUTION_FAILED,
            )
        if not isinstance(result, ToolResultBase):
            return Observation(
                status=ToolCallStatus.FAILED,
                summary="tool result is invalid",
                error_code=ErrorCode.TOOL_EXECUTION_FAILED,
            )
        payload = result.model_dump(mode="json")
        encoded = result.model_dump_json().encode("utf-8")
        if len(encoded) > definition.max_output_bytes:
            return Observation(
                status=ToolCallStatus.FAILED,
                summary="tool output limit exceeded",
                error_code=ErrorCode.TOOL_EXECUTION_FAILED,
            )
        for key in ("summary", "duration_ms", "made_progress", "truncated", "artifact_ids"):
            payload.pop(key, None)
        artifact_ids = tuple(result.artifact_ids)
        return Observation(
            status=ToolCallStatus.SUCCEEDED,
            summary=result.summary,
            structured_data=cast(dict[str, JsonValue], payload),
            artifact_refs=artifact_ids,
            truncated=result.truncated,
            duration_ms=result.duration_ms,
            made_progress=result.made_progress,
        )


def _preview(arguments: DomainModel) -> dict[str, JsonValue]:
    data = arguments.model_dump(mode="json")
    preview: dict[str, JsonValue] = {}
    for key, value in data.items():
        if isinstance(value, (str, int, float, bool)) or value is None:
            if isinstance(value, str) and len(value) > 500:
                preview[key] = f"{value[:497]}..."
            else:
                preview[key] = value
        elif isinstance(value, list):
            preview[key] = value[:20]
    return preview
