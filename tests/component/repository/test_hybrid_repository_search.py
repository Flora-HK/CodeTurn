import asyncio
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from codeturn.adapters.search.local_index import LocalRepositoryIndex
from codeturn.adapters.workspace.handles import WorkspaceHandle, WorkspaceHandleStore
from codeturn.domain.workspace import WorkspaceRef

NOW = datetime(2026, 12, 5, 14, tzinfo=UTC)
WORKSPACE_ID = UUID(int=1001)


class SemanticEmbeddingProvider:
    def __init__(self, *, fail_code: bool = False) -> None:
        self.fail_code = fail_code

    async def embed_documents(self, model, texts, *, timeout_seconds, prefix=""):
        _ = timeout_seconds
        if self.fail_code and model.startswith("jinaai/"):
            raise RuntimeError("code model unavailable")
        return tuple(_vector(model, f"{prefix}{text}") for text in texts)

    async def embed_query(self, model, query, *, timeout_seconds):
        _ = timeout_seconds
        if self.fail_code and model.startswith("jinaai/"):
            raise RuntimeError("code model unavailable")
        return _vector(model, f"query {query}")

    async def warmup(self, model, *, timeout_seconds):
        _ = model, timeout_seconds


def _vector(model: str, text: str) -> tuple[float, ...]:
    dimension = 768 if model.startswith("jinaai/") else 1024
    if model.startswith("jinaai/") and text.casefold().startswith("query "):
        return (0.0,) * dimension
    matches = (
        "config" in text.casefold()
        if model.startswith("jinaai/")
        else "中文配置查询" in text or "config" in text.casefold()
    )
    vector = [0.0] * dimension
    vector[0 if matches else 1] = 1.0
    return tuple(vector)


def make_index(
    tmp_path: Path,
    *,
    fail_code: bool = False,
) -> tuple[LocalRepositoryIndex, WorkspaceRef]:
    root = tmp_path / "repository"
    (root / "src").mkdir(parents=True)
    (root / "src" / "config.py").write_text(
        "def load_config() -> str:\n    return 'settings'\n",
        encoding="utf-8",
    )
    (root / "src" / "server.py").write_text(
        "def start_server() -> None:\n    pass\n",
        encoding="utf-8",
    )
    handles = WorkspaceHandleStore()
    handles.add(WorkspaceHandle(WORKSPACE_ID, root, tmp_path))
    reference = WorkspaceRef(
        workspace_id=WORKSPACE_ID,
        base_commit="f" * 40,
        created_at=NOW,
    )
    index = LocalRepositoryIndex(
        index_root=tmp_path / "indexes",
        handles=handles,
        embedding_provider=SemanticEmbeddingProvider(fail_code=fail_code),
    )
    return index, reference


def test_dual_dense_and_rrf_return_cross_language_semantic_hits(
    tmp_path: Path,
) -> None:
    index, reference = make_index(tmp_path)

    result = asyncio.run(
        index.search_hybrid(
            reference,
            "中文配置查询",
            limit=5,
            timeout_seconds=1,
        )
    )

    assert result.hits
    assert result.hits[0].path == "src/config.py"
    assert result.hits[0].multilingual_dense_rank == 1
    assert result.hits[0].rrf_score > 0
    assert not result.degraded


def test_code_dense_failure_degrades_to_remaining_channels(tmp_path: Path) -> None:
    index, reference = make_index(tmp_path, fail_code=True)

    result = asyncio.run(
        index.search_hybrid(
            reference,
            "load_config",
            limit=5,
            timeout_seconds=1,
        )
    )

    assert result.degraded
    assert "code_dense" in result.missing_channels
    assert result.hits[0].path == "src/config.py"
    assert result.candidate_counts["bm25"] > 0
