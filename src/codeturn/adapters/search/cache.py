import json
from enum import StrEnum
from pathlib import Path
from uuid import UUID

from pydantic import ValidationError

from codeturn.domain.base import DomainModel
from codeturn.domain.enums import RepositoryIndexStatus
from codeturn.domain.extensions import RepositoryIndexMetadata


class RepositoryIndexDecision(StrEnum):
    REUSE = "REUSE"
    INCREMENTAL = "INCREMENTAL"
    REBUILD = "REBUILD"


class RepositoryIndexRequirements(DomainModel):
    chunker_version: str
    index_format_version: str
    bm25_config_version: str
    embedding_models: tuple[str, ...]
    embedding_dimensions: tuple[int, ...]
    reranker_model: str


class RepositoryIndexCache:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    def index_directory(self, workspace_id: UUID) -> Path:
        return self._root / str(workspace_id)

    def manifest_path(self, workspace_id: UUID) -> Path:
        return self.index_directory(workspace_id) / "manifest.json"

    def write(self, workspace_id: UUID, metadata: RepositoryIndexMetadata) -> None:
        directory = self.index_directory(workspace_id)
        directory.mkdir(parents=True, exist_ok=True)
        destination = self.manifest_path(workspace_id)
        temporary = destination.with_suffix(".json.tmp")
        temporary.write_text(
            json.dumps(
                metadata.model_dump(mode="json"),
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ),
            encoding="utf-8",
        )
        temporary.replace(destination)

    def decide(
        self,
        workspace_id: UUID,
        *,
        manifest_sha256: str,
        requirements: RepositoryIndexRequirements,
    ) -> RepositoryIndexDecision:
        path = self.manifest_path(workspace_id)
        try:
            metadata = RepositoryIndexMetadata.model_validate_json(path.read_bytes())
        except (OSError, ValidationError, ValueError):
            return RepositoryIndexDecision.REBUILD
        if metadata.status is not RepositoryIndexStatus.READY:
            return RepositoryIndexDecision.REBUILD
        if (
            metadata.chunker_version != requirements.chunker_version
            or metadata.index_format_version != requirements.index_format_version
            or metadata.bm25_config_version != requirements.bm25_config_version
            or metadata.embedding_models != requirements.embedding_models
            or metadata.embedding_dimensions != requirements.embedding_dimensions
            or metadata.reranker_model != requirements.reranker_model
        ):
            return RepositoryIndexDecision.REBUILD
        if metadata.manifest_sha256 == manifest_sha256:
            return RepositoryIndexDecision.REUSE
        return RepositoryIndexDecision.INCREMENTAL
