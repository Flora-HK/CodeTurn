from dataclasses import dataclass

from repairpilot.domain.base import DomainModel
from repairpilot.domain.enums import ToolPermissionMode, ToolRiskLevel
from repairpilot.runtime.tools.schemas import (
    ApplyPatchArguments,
    ApplyPatchResult,
    GitDiffArguments,
    GitDiffResult,
    ListFilesArguments,
    ListFilesResult,
    ReadFileArguments,
    ReadFileResult,
    RunTestsArguments,
    RunTestsResult,
    SearchCodeArguments,
    SearchCodeResult,
)


@dataclass(frozen=True, slots=True)
class ToolDefinition:
    name: str
    description: str
    arguments_model: type[DomainModel]
    result_model: type[DomainModel]
    permission_mode: ToolPermissionMode
    risk_level: ToolRiskLevel
    timeout_seconds: int
    max_output_bytes: int
    requires_artifact: bool
    has_side_effects: bool


DEFAULT_TOOL_DEFINITIONS = (
    ToolDefinition(
        "list_files",
        "List files under a workspace-relative path.",
        ListFilesArguments,
        ListFilesResult,
        ToolPermissionMode.READ_ONLY,
        ToolRiskLevel.READ,
        10,
        131_072,
        False,
        False,
    ),
    ToolDefinition(
        "search_code",
        "Search text in workspace source files.",
        SearchCodeArguments,
        SearchCodeResult,
        ToolPermissionMode.READ_ONLY,
        ToolRiskLevel.READ,
        10,
        131_072,
        False,
        False,
    ),
    ToolDefinition(
        "read_file",
        "Read a bounded line range from a workspace file.",
        ReadFileArguments,
        ReadFileResult,
        ToolPermissionMode.READ_ONLY,
        ToolRiskLevel.READ,
        10,
        262_144,
        True,
        False,
    ),
    ToolDefinition(
        "apply_patch",
        "Apply one bounded unified diff inside a workspace.",
        ApplyPatchArguments,
        ApplyPatchResult,
        ToolPermissionMode.ASK,
        ToolRiskLevel.WRITE,
        30,
        65_536,
        True,
        True,
    ),
    ToolDefinition(
        "run_tests",
        "Run the run-declared test command with bounded targets.",
        RunTestsArguments,
        RunTestsResult,
        ToolPermissionMode.ASK,
        ToolRiskLevel.PROCESS,
        600,
        262_144,
        True,
        True,
    ),
    ToolDefinition(
        "git_diff",
        "Read a bounded workspace diff.",
        GitDiffArguments,
        GitDiffResult,
        ToolPermissionMode.READ_ONLY,
        ToolRiskLevel.READ,
        10,
        262_144,
        True,
        False,
    ),
)
