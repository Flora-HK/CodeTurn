import asyncio
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import cast

from pydantic import JsonValue, ValidationError

from repairpilot.domain.actions import RequestApprovalAction, ToolCallAction
from repairpilot.domain.base import DomainModel
from repairpilot.domain.enums import PolicyDecision, ToolCallStatus
from repairpilot.domain.errors import DomainError, ErrorCode
from repairpilot.domain.run import AgentRun
from repairpilot.domain.tooling import Observation, arguments_digest
from repairpilot.runtime.tooling import ToolExecutionResult
from repairpilot.runtime.tools.approval import approval_arguments_preview
from repairpilot.runtime.tools.catalog import DEFAULT_TOOL_DEFINITIONS, ToolDefinition
from repairpilot.runtime.tools.policy import ToolPolicy, ToolPolicyConfig
from repairpilot.runtime.tools.schemas import ToolResultBase

ToolHandler = Callable[[DomainModel, AgentRun], Awaitable[DomainModel]]


class ToolExecutionFailure(RuntimeError):
    def __init__(
        self,
        message: str,
        *,
        code: ErrorCode = ErrorCode.TOOL_EXECUTION_FAILED,
    ) -> None:
        self.code = code
        super().__init__(message)


@dataclass(frozen=True, slots=True)
class PreparedToolCall:
    tool_name: str
    definition: ToolDefinition | None
    arguments: DomainModel | None
    decision: PolicyDecision
    error_code: ErrorCode | None
    reason: str
    arguments_digest: str
    arguments_preview: dict[str, JsonValue]


class ToolRegistry:
    def __init__(
        self,
        *,
        handlers: Mapping[str, ToolHandler],
        auto_enabled_tools: frozenset[str] = frozenset(),
        definitions: tuple[ToolDefinition, ...] = DEFAULT_TOOL_DEFINITIONS,
    ) -> None:
        self._handlers = dict(handlers)
        self._definitions = {item.name: item for item in definitions}
        self._policy = ToolPolicy()
        self._policy_config = ToolPolicyConfig(auto_enabled_tools=auto_enabled_tools)

    def prepare(
        self,
        action: ToolCallAction | RequestApprovalAction,
        run: AgentRun,
    ) -> PreparedToolCall:
        _ = run
        digest = arguments_digest(action.arguments)
        definition = self._definitions.get(action.tool_name)
        if definition is None:
            return PreparedToolCall(
                action.tool_name,
                None,
                None,
                PolicyDecision.DENY,
                ErrorCode.TOOL_NOT_FOUND,
                "tool is not registered",
                digest,
                {},
            )
        try:
            arguments = definition.arguments_model.model_validate(action.arguments)
        except ValidationError:
            return PreparedToolCall(
                action.tool_name,
                definition,
                None,
                PolicyDecision.DENY,
                ErrorCode.TOOL_ARGUMENT_INVALID,
                "tool arguments are invalid",
                digest,
                {},
            )

        decision = self._policy.decide(definition, self._policy_config)
        error_code = ErrorCode.TOOL_DENIED if decision is PolicyDecision.DENY else None
        return PreparedToolCall(
            action.tool_name,
            definition,
            arguments,
            decision,
            error_code,
            "permission decided",
            digest,
            approval_arguments_preview(definition, arguments),
        )

    async def execute(
        self,
        prepared: PreparedToolCall,
        run: AgentRun,
    ) -> ToolExecutionResult:
        return await self._execute(prepared, run, approved=False)

    async def execute_approved(
        self,
        prepared: PreparedToolCall,
        run: AgentRun,
    ) -> ToolExecutionResult:
        return await self._execute(prepared, run, approved=True)

    async def _execute(
        self,
        prepared: PreparedToolCall,
        run: AgentRun,
        *,
        approved: bool,
    ) -> ToolExecutionResult:
        if (
            (not approved and prepared.decision is not PolicyDecision.ALLOW)
            or prepared.definition is None
            or prepared.arguments is None
        ):
            raise ToolExecutionFailure("tool call is not allowed")

        handler = self._handlers.get(prepared.tool_name)
        if handler is None:
            raise ToolExecutionFailure("tool handler is not configured")
        try:
            async with asyncio.timeout(prepared.definition.timeout_seconds):
                raw_result = await handler(prepared.arguments, run)
            result = prepared.definition.result_model.model_validate(raw_result)
        except TimeoutError as exc:
            raise ToolExecutionFailure(
                "tool execution timed out",
                code=ErrorCode.TOOL_TIMEOUT,
            ) from exc
        except ToolExecutionFailure:
            raise
        except DomainError as exc:
            raise ToolExecutionFailure("tool execution failed", code=exc.code) from exc
        except Exception as exc:
            raise ToolExecutionFailure("tool execution failed") from exc

        if not isinstance(result, ToolResultBase):
            raise ToolExecutionFailure("tool result model is invalid")
        payload = result.model_dump(mode="json")
        encoded = result.model_dump_json().encode("utf-8")
        if len(encoded) > prepared.definition.max_output_bytes:
            raise ToolExecutionFailure("tool output limit exceeded")
        for key in ("summary", "duration_ms", "made_progress"):
            payload.pop(key, None)
        structured = cast(dict[str, JsonValue], payload)
        observation = Observation(
            status=ToolCallStatus.SUCCEEDED,
            summary=result.summary,
            structured_data=structured,
            truncated=result.truncated,
            duration_ms=result.duration_ms,
        )
        return ToolExecutionResult(
            observation=observation,
            made_progress=result.made_progress,
        )
