from pathlib import Path

import pytest

from codeturn.config.settings import Settings


def test_repository_cache_roots_default_below_artifact_root(tmp_path: Path) -> None:
    artifacts = tmp_path / "artifacts"
    settings = Settings(_env_file=None, artifact_root=artifacts)

    assert settings.effective_model_cache_root == artifacts / "model-cache" / "fastembed"
    assert settings.effective_repository_index_root == artifacts / "repository-index"
    assert settings.repository_code_embedding_model == "jinaai/jina-embeddings-v2-base-code"
    assert settings.repository_multilingual_embedding_model == (
        "intfloat/multilingual-e5-large"
    )
    assert settings.repository_reranker_model == "BAAI/bge-reranker-base"


def test_repository_model_cache_cannot_be_inside_workspace(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    with pytest.raises(ValueError, match="model cache"):
        Settings(
            _env_file=None,
            workspace_root=workspace,
            artifact_root=tmp_path / "artifacts",
            repository_model_cache_root=workspace / "cache",
        )
