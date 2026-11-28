from typing import Annotated
from uuid import UUID

from pydantic import Field, model_validator

from repairpilot.domain.base import DomainModel

WorkspacePath = Annotated[str, Field(min_length=1, max_length=1_024)]


class ToolResultBase(DomainModel):
    summary: str = Field(min_length=1, max_length=8_000)
    truncated: bool = False
    duration_ms: int = Field(default=0, ge=0)
    made_progress: bool = False


class ListFilesArguments(DomainModel):
    path: WorkspacePath = "."
    recursive: bool = False
    include_hidden: bool = False
    max_entries: int = Field(default=500, ge=1, le=2_000)


class FileEntry(DomainModel):
    path: WorkspacePath
    is_file: bool
    size_bytes: int = Field(ge=0)


class ListFilesResult(ToolResultBase):
    entries: tuple[FileEntry, ...] = Field(default=(), max_length=2_000)


class SearchCodeArguments(DomainModel):
    query: str = Field(min_length=1, max_length=512)
    path: WorkspacePath = "."
    glob: str = Field(default="**/*.py", min_length=1, max_length=256)
    case_sensitive: bool = False
    max_results: int = Field(default=100, ge=1, le=200)


class CodeMatch(DomainModel):
    path: WorkspacePath
    line: int = Field(ge=1)
    preview: str = Field(max_length=500)


class SearchCodeResult(ToolResultBase):
    matches: tuple[CodeMatch, ...] = Field(default=(), max_length=200)


class ReadFileArguments(DomainModel):
    path: WorkspacePath
    start_line: int = Field(default=1, ge=1)
    end_line: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def validate_range(self) -> ReadFileArguments:
        if self.end_line is not None and self.end_line < self.start_line:
            raise ValueError("end_line must be >= start_line")
        if self.end_line is not None and self.end_line - self.start_line + 1 > 500:
            raise ValueError("line range cannot exceed 500")
        return self


class ReadFileResult(ToolResultBase):
    path: WorkspacePath
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)
    content: str = Field(max_length=200_000)


class ApplyPatchArguments(DomainModel):
    unified_diff: str = Field(min_length=1, max_length=200_000)


class ApplyPatchResult(ToolResultBase):
    changed_paths: tuple[WorkspacePath, ...] = Field(default=(), max_length=1_000)
    patch_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    bytes_applied: int = Field(ge=0)
    artifact_id: UUID | None = None


class RunTestsArguments(DomainModel):
    targets: tuple[str, ...] = Field(default=(), max_length=16)
    timeout_seconds: int = Field(default=300, ge=1, le=600)


class RunTestsResult(ToolResultBase):
    command: tuple[str, ...] = Field(min_length=1, max_length=64)
    exit_code: int
    timed_out: bool
    tests_passed: int | None = Field(default=None, ge=0)
    tests_failed: int | None = Field(default=None, ge=0)
    stdout_artifact_id: UUID | None = None
    stderr_artifact_id: UUID | None = None


class GitDiffArguments(DomainModel):
    paths: tuple[WorkspacePath, ...] = Field(default=(), max_length=100)
    context_lines: int = Field(default=3, ge=0, le=10)
    include_untracked: bool = False


class GitDiffResult(ToolResultBase):
    diff: str = Field(max_length=200_000)
    changed_files: int = Field(ge=0)
