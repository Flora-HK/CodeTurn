from uuid import UUID

from pydantic import Field, model_validator

from codeturn.domain.base import DomainModel
from codeturn.domain.extensions import RepositorySearchHit


class ToolResultBase(DomainModel):
    summary: str = Field(min_length=1, max_length=8000)
    truncated: bool = False
    duration_ms: int = Field(default=0, ge=0)
    made_progress: bool = False
    artifact_ids: tuple[UUID, ...] = Field(default=(), max_length=64)


class ListFilesArguments(DomainModel):
    path: str = Field(default=".", min_length=1, max_length=1024)
    recursive: bool = False
    depth: int = Field(default=1, ge=1, le=20)
    include_hidden: bool = False
    max_entries: int = Field(default=500, ge=1, le=2000)


class FileEntry(DomainModel):
    path: str
    size_bytes: int = Field(ge=0)


class ListFilesResult(ToolResultBase):
    entries: tuple[FileEntry, ...] = Field(default=(), max_length=2000)


class GlobArguments(DomainModel):
    pattern: str = Field(min_length=1, max_length=256)
    max_results: int = Field(default=200, ge=1, le=1000)


class GlobResult(ToolResultBase):
    paths: tuple[str, ...] = Field(default=(), max_length=1000)


class RepositoryOverviewArguments(DomainModel):
    max_entries: int = Field(default=100, ge=1, le=500)


class RepositoryOverviewResult(ToolResultBase):
    top_level: tuple[str, ...] = Field(default=(), max_length=500)
    entry_files: tuple[str, ...] = Field(default=(), max_length=100)
    file_types: dict[str, int] = Field(default_factory=dict)
    total_files: int = Field(default=0, ge=0)


class SearchCodeArguments(DomainModel):
    query: str = Field(min_length=1, max_length=512)
    path: str = Field(default=".", min_length=1, max_length=1024)
    glob: str = Field(default="**/*.py", min_length=1, max_length=256)
    case_sensitive: bool = False
    max_results: int = Field(default=100, ge=1, le=200)


class CodeMatch(DomainModel):
    path: str
    line: int = Field(ge=1)
    preview: str = Field(max_length=500)


class SearchCodeResult(ToolResultBase):
    matches: tuple[CodeMatch, ...] = Field(default=(), max_length=200)


class SearchRepositoryArguments(DomainModel):
    query: str = Field(min_length=1, max_length=512)
    limit: int = Field(default=8, ge=1, le=20)
    paths: tuple[str, ...] = Field(default=(), max_length=20)
    language: str | None = Field(default=None, min_length=1, max_length=64)
    include_tests: bool = True


class SearchRepositoryResult(ToolResultBase):
    query: str
    strategy: str
    index_id: str
    degraded: bool
    missing_channels: tuple[str, ...] = ()
    candidate_counts: dict[str, int] = Field(default_factory=dict)
    index_file_count: int = Field(default=0, ge=0)
    index_chunk_count: int = Field(default=0, ge=0)
    index_decision: str = Field(default="", max_length=32)
    invalid_reference_count: int = Field(default=0, ge=0)
    no_result: bool = False
    hits: tuple[RepositorySearchHit, ...] = Field(default=(), max_length=20)
    untrusted_evidence: bool = True


class ReadFileArguments(DomainModel):
    path: str = Field(min_length=1, max_length=1024)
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
    path: str
    start_line: int
    end_line: int
    content: str = Field(max_length=200_000)


class GitDiffArguments(DomainModel):
    paths: tuple[str, ...] = Field(default=(), max_length=100)
    context_lines: int = Field(default=3, ge=0, le=10)
    include_untracked: bool = False


class GitDiffResult(ToolResultBase):
    diff: str = Field(max_length=200_000)
    changed_files: int = Field(ge=0)


class ApplyPatchArguments(DomainModel):
    unified_diff: str = Field(min_length=1, max_length=200_000)


class ApplyPatchResult(ToolResultBase):
    changed_paths: tuple[str, ...] = Field(default=(), max_length=1000)
    patch_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    bytes_applied: int = Field(ge=0)


class RunTestsArguments(DomainModel):
    targets: tuple[str, ...] = Field(default=(), max_length=16)
    timeout_seconds: int = Field(default=300, ge=1, le=600)


class RunTestsResult(ToolResultBase):
    command: tuple[str, ...] = Field(min_length=1, max_length=64)
    exit_code: int
    timed_out: bool
    tests_passed: int | None = Field(default=None, ge=0)
    tests_failed: int | None = Field(default=None, ge=0)
    failed_tests: tuple[str, ...] = Field(default=(), max_length=200)
    stdout_summary: str = Field(default="", max_length=8000)
    stderr_summary: str = Field(default="", max_length=8000)
