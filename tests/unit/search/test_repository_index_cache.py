from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from codeturn.adapters.search.cache import (
    RepositoryIndexCache,
    RepositoryIndexDecision,
    RepositoryIndexRequirements,
)
from codeturn.domain.enums import RepositoryIndexStatus
from codeturn.domain.extensions import RepositoryIndexMetadata

NOW = datetime(2026, 12, 5, 12, tzinfo=UTC)
WORKSPACE_ID = UUID(int=801)


def requirements() -> RepositoryIndexRequirements:
    return RepositoryIndexRequirements(
        chunker_version="chunker-v1",
        index_format_version="index-v1",
        bm25_config_version="bm25f-v1",
        embedding_models=(
            "jinaai/jina-embeddings-v2-base-code",
            "intfloat/multilingual-e5-large",
        ),
        embedding_dimensions=(768, 1024),
        reranker_model="BAAI/bge-reranker-base",
    )


def metadata(manifest_sha256: str) -> RepositoryIndexMetadata:
    return RepositoryIndexMetadata(
        index_id="index-1",
        workspace_id=WORKSPACE_ID,
        base_commit="d" * 40,
        manifest_sha256=manifest_sha256,
        chunker_version="chunker-v1",
        index_format_version="index-v1",
        bm25_config_version="bm25f-v1",
        embedding_models=(
            "jinaai/jina-embeddings-v2-base-code",
            "intfloat/multilingual-e5-large",
        ),
        embedding_dimensions=(768, 1024),
        reranker_model="BAAI/bge-reranker-base",
        created_at=NOW,
        status=RepositoryIndexStatus.READY,
    )


def test_index_cache_reuses_identical_manifest_and_invalidates_versions(
    tmp_path: Path,
) -> None:
    cache = RepositoryIndexCache(tmp_path)
    cache.write(WORKSPACE_ID, metadata("a" * 64))

    reused = cache.decide(
        WORKSPACE_ID,
        manifest_sha256="a" * 64,
        requirements=requirements(),
    )
    changed = cache.decide(
        WORKSPACE_ID,
        manifest_sha256="b" * 64,
        requirements=requirements(),
    )
    incompatible = cache.decide(
        WORKSPACE_ID,
        manifest_sha256="a" * 64,
        requirements=requirements().model_copy(update={"chunker_version": "chunker-v2"}),
    )

    assert reused is RepositoryIndexDecision.REUSE
    assert changed is RepositoryIndexDecision.INCREMENTAL
    assert incompatible is RepositoryIndexDecision.REBUILD


def test_missing_or_corrupt_manifest_requires_full_rebuild(tmp_path: Path) -> None:
    cache = RepositoryIndexCache(tmp_path)

    missing = cache.decide(
        WORKSPACE_ID,
        manifest_sha256="a" * 64,
        requirements=requirements(),
    )
    manifest = cache.manifest_path(WORKSPACE_ID)
    manifest.parent.mkdir(parents=True)
    manifest.write_text("{not-json", encoding="utf-8")
    corrupt = cache.decide(
        WORKSPACE_ID,
        manifest_sha256="a" * 64,
        requirements=requirements(),
    )

    assert missing is RepositoryIndexDecision.REBUILD
    assert corrupt is RepositoryIndexDecision.REBUILD
