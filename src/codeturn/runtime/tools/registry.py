import asyncio
import json
import shlex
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
from codeturn.runtime.tools.projections import (
    ModelViewProjector,
    project_apply_patch,
    project_git_diff,
    project_glob,
    project_list_files,
    project_read_file,
    project_repository_overview,
    project_run_tests,
    project_search_code,
    project_search_repository,
)
from codeturn.runtime.tools.schemas import (
    ApplyPatchArguments,
    ApplyPatchResult,
    GitDiffArguments,
    GitDiffResult,
    GlobArguments,
    GlobResult,
    ListFilesArguments,
    ListFilesResult,
    ReadFileArguments,
    ReadFileResult,
    RepositoryOverviewArguments,
    RepositoryOverviewResult,
    RunTestsArguments,
    RunTestsResult,
    SearchCodeArguments,
    SearchCodeResult,
    SearchRepositoryArguments,
    SearchRepositoryResult,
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
    model_view_projector: ModelViewProjector
    max_model_view_chars: int = 16_000


DEFAULT_TOOL_DEFINITIONS = (
    ToolDefinition(
        "list_files",
        (
            "List workspace files. Defaults to one level; increase depth or set "
            "recursive only when needed."
        ),
        ListFilesArguments,
        ListFilesResult,
        PolicyDecision.ALLOW,
        ToolRisk.READ,
        10,
        131_072,
        False,
        project_list_files,
    ),
    ToolDefinition(
        "glob",
        "Find workspace files matching a bounded glob pattern.",
        GlobArguments,
        GlobResult,
        PolicyDecision.ALLOW,
        ToolRisk.READ,
        10,
        131_072,
        False,
        project_glob,
    ),
    ToolDefinition(
        "repository_overview",
        "Summarize top-level repository structure, entry files and file types.",
        RepositoryOverviewArguments,
        RepositoryOverviewResult,
        PolicyDecision.ALLOW,
        ToolRisk.READ,
        15,
        131_072,
        False,
        project_repository_overview,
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
        project_search_code,
    ),
    ToolDefinition(
        "search_repository",
        "Search repository code with hybrid retrieval and traceable line references.",
        SearchRepositoryArguments,
        SearchRepositoryResult,
        PolicyDecision.ALLOW,
        ToolRisk.READ,
        900,
        262_144,
        False,
        project_search_repository,
        24_000,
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
        project_read_file,
        16_000,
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
        project_git_diff,
        16_000,
    ),
    ToolDefinition(
        "apply_patch",
        "Apply one bounded unified diff inside the bound workspace.",
        ApplyPatchArguments,
        ApplyPatchResult,
        PolicyDecision.ASK,
        ToolRisk.WRITE,
        30,
        65_536,
        True,
        project_apply_patch,
        8_000,
    ),
    ToolDefinition(
        "run_tests",
        "Run the Project Session test command with bounded targets.",
        RunTestsArguments,
        RunTestsResult,
        PolicyDecision.ASK,
        ToolRisk.PROCESS,
        600,
        262_144,
        True,
        project_run_tests,
        16_000,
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
            arguments_preview=_approval_preview(definition, arguments),
            reason=decision.reason,
            error_code=(
                ErrorCode.TOOL_DENIED if definition.decision is PolicyDecision.DENY else None
            ),
        )

    async def execute(
        self,
        prepared: PreparedToolCall,
        scope: ToolExecutionScope,
        *,
        approved: bool = False,
    ) -> Observation:
        definition = self._definitions.get(prepared.tool_name)
        handler = self._handlers.get(prepared.tool_name)
        if (
            definition is None
            or handler is None
            or (
                prepared.decision is not PolicyDecision.ALLOW
                and not (
                    approved
                    and prepared.decision is PolicyDecision.ASK
                    and prepared.error_code is None
                )
            )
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
        try:
            model_view = definition.model_view_projector(
                result,
                arguments,
                definition.max_model_view_chars,
            )
            model_view_size = len(
                json.dumps(
                    model_view,
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                )
            )
        except Exception:
            return Observation(
                status=ToolCallStatus.FAILED,
                summary="tool model view projection failed",
                error_code=ErrorCode.TOOL_EXECUTION_FAILED,
            )
        if model_view_size > definition.max_model_view_chars:
            return Observation(
                status=ToolCallStatus.FAILED,
                summary="tool model view exceeds configured limit",
                error_code=ErrorCode.TOOL_EXECUTION_FAILED,
            )
        return Observation(
            status=ToolCallStatus.SUCCEEDED,
            summary=result.summary,
            structured_data=cast(dict[str, JsonValue], payload),
            model_view=model_view,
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


def _approval_preview(
    definition: ToolDefinition,
    arguments: DomainModel,
) -> dict[str, JsonValue]:
    if definition.name == "apply_patch" and isinstance(arguments, ApplyPatchArguments):
        paths = _preview_patch_paths(arguments.unified_diff)
        changed_paths: list[JsonValue] = list(paths[:50])
        return {
            "changed_paths": changed_paths,
            "patch_bytes": len(arguments.unified_diff.encode("utf-8")),
            "paths_truncated": len(paths) > 50,
        }
    return _preview(arguments)


def _preview_patch_paths(diff: str) -> list[str]:
    paths: list[str] = []
    for line in diff.splitlines():
        if not line.startswith("diff --git "):
            continue
        try:
            values = shlex.split(line.removeprefix("diff --git "))
        except ValueError:
            continue
        for value in values:
            if value.startswith("b/"):
                path = value[2:]
                if path and path not in paths:
                    paths.append(path)
    return paths
