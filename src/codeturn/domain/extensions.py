from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field

from codeturn.domain.base import DomainModel
from codeturn.domain.enums import PolicyDecision, RepositoryIndexStatus, ToolRisk


class ToolManifest(DomainModel):
    name: str = Field(min_length=1, max_length=128)
    description: str = Field(min_length=1, max_length=1000)
    source: Literal["builtin", "mcp", "skill"] = "builtin"
    version: str = Field(default="1", min_length=1, max_length=64)
    risk: ToolRisk
    decision: PolicyDecision
    has_side_effects: bool


class RepositorySearchHit(DomainModel):
    path: str
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)
    symbol: str | None = None
    preview: str = Field(max_length=500)
    bm25_rank: int | None = Field(default=None, ge=1)
    code_dense_rank: int | None = Field(default=None, ge=1)
    multilingual_dense_rank: int | None = Field(default=None, ge=1)
    rrf_score: float = 0.0
    rerank_score: float | None = None
    artifact_id: UUID | None = None


class RepositorySearchEvidence(DomainModel):
    query: str = Field(min_length=1, max_length=512)
    strategy: str = Field(default="legacy", min_length=1, max_length=64)
    index_id: str = Field(default="", max_length=64)
    degraded: bool = False
    missing_channels: tuple[str, ...] = Field(default=(), max_length=16)
    candidate_counts: dict[str, int] = Field(default_factory=dict)
    index_file_count: int = Field(default=0, ge=0)
    index_chunk_count: int = Field(default=0, ge=0)
    index_decision: str = Field(default="", max_length=32)
    invalid_reference_count: int = Field(default=0, ge=0)
    no_result: bool = False
    hits: tuple[RepositorySearchHit, ...] = Field(default=(), max_length=200)
    truncated: bool = False
    duration_ms: int = Field(default=0, ge=0)
    artifact_id: UUID | None = None


class RepositoryFileInfo(DomainModel):
    path: str = Field(min_length=1, max_length=1024)
    language: str = Field(min_length=1, max_length=64)
    size_bytes: int = Field(ge=0)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    is_test: bool = False


class RepositoryScanResult(DomainModel):
    files: tuple[RepositoryFileInfo, ...] = Field(default=(), max_length=20_000)
    manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    excluded_by_reason: dict[str, int] = Field(default_factory=dict)
    truncated: bool = False


class RepositoryChunk(DomainModel):
    chunk_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    path: str = Field(min_length=1, max_length=1024)
    language: str = Field(min_length=1, max_length=64)
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)
    symbol: str | None = Field(default=None, max_length=1024)
    symbol_kind: str = Field(default="symbol", min_length=1, max_length=64)
    content: str = Field(min_length=1, max_length=200_000)
    content_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    chunk_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    is_test: bool = False


class RepositoryMapSymbol(DomainModel):
    name: str = Field(min_length=1, max_length=1024)
    kind: str = Field(min_length=1, max_length=64)
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)


class RepositoryMapFile(DomainModel):
    path: str = Field(min_length=1, max_length=1024)
    language: str = Field(min_length=1, max_length=64)
    size_bytes: int = Field(ge=0)
    symbols: tuple[RepositoryMapSymbol, ...] = Field(default=(), max_length=200)
    imports: tuple[str, ...] = Field(default=(), max_length=200)
    is_test: bool = False
    related_tests: tuple[str, ...] = Field(default=(), max_length=100)


class RepositoryMap(DomainModel):
    index_id: str = Field(min_length=1, max_length=64)
    workspace_id: UUID
    base_commit: str = Field(min_length=1, max_length=128)
    manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    files: tuple[RepositoryMapFile, ...] = Field(default=(), max_length=20_000)
    omitted_files: int = Field(default=0, ge=0)
    excluded_by_reason: dict[str, int] = Field(default_factory=dict)
    truncated: bool = False
    estimated_tokens: int = Field(default=0, ge=0)
    chunker_version: str = Field(default="chunker-v1", min_length=1, max_length=64)
    map_format_version: str = Field(default="map-v1", min_length=1, max_length=64)


class RepositoryIndexMetadata(DomainModel):
    index_id: str = Field(min_length=1, max_length=64)
    workspace_id: UUID
    base_commit: str = Field(min_length=1, max_length=128)
    manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    chunker_version: str = Field(min_length=1, max_length=64)
    index_format_version: str = Field(min_length=1, max_length=64)
    bm25_config_version: str = Field(min_length=1, max_length=64)
    embedding_models: tuple[str, ...] = Field(min_length=1, max_length=16)
    embedding_dimensions: tuple[int, ...] = Field(min_length=1, max_length=16)
    reranker_model: str = Field(min_length=1, max_length=256)
    created_at: datetime
    status: RepositoryIndexStatus


class SkillContext(DomainModel):
    skill_id: str = Field(min_length=1, max_length=128)
    version: str = Field(min_length=1, max_length=64)
    instructions: tuple[str, ...] = Field(default=(), max_length=100)
    resource_artifact_ids: tuple[UUID, ...] = Field(default=(), max_length=100)
