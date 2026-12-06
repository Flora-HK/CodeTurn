import asyncio
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from codeturn.adapters.search.local_index import LocalRepositoryIndex
from codeturn.adapters.workspace.handles import WorkspaceHandle, WorkspaceHandleStore
from codeturn.domain.workspace import WorkspaceRef

NOW = datetime(2026, 12, 5, 15, tzinfo=UTC)
WORKSPACE_ID = UUID(int=1101)


class Embeddings:
    async def embed_documents(self, model, texts, *, timeout_seconds, prefix=""):
        _ = model, timeout_seconds, prefix
        return tuple((1.0,) * 768 if model.startswith("jinaai/") else (1.0,) * 1024 for _ in texts)

    async def embed_query(self, model, query, *, timeout_seconds):
        _ = query, timeout_seconds
        return (1.0,) * (768 if model.startswith("jinaai/") else 1024)

    async def warmup(self, model, *, timeout_seconds):
        _ = model, timeout_seconds


class Reranker:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail

    async def rerank(self, query, documents, *, timeout_seconds):
        _ = query, timeout_seconds
        if self.fail:
            raise RuntimeError("reranker unavailable")
        scores = []
        for index, document in enumerate(documents):
            if "gamma" in document:
                score = 3.0
            elif "beta" in document:
                score = 2.0
            else:
                score = 1.0
            scores.append((score, index))
        return tuple(scores)


class FixedScoreReranker:
    def __init__(self, scores: tuple[float, ...]) -> None:
        self._scores = scores

    async def rerank(self, query, documents, *, timeout_seconds):
        _ = query, timeout_seconds
        return tuple(
            (self._scores[min(index, len(self._scores) - 1)], index)
            for index, _document in enumerate(documents)
        )


def make_index(
    tmp_path: Path,
    *,
    reranker_fails: bool = False,
    reranker: object | None = None,
) -> tuple[LocalRepositoryIndex, WorkspaceRef]:
    root = tmp_path / "repository"
    (root / "src").mkdir(parents=True)
    (root / "src" / "alpha.py").write_text(
        "# alpha before\n\ndef service_alpha() -> str:\n    return 'alpha'\n\n# alpha after\n",
        encoding="utf-8",
    )
    (root / "src" / "beta.py").write_text(
        "def service_beta() -> str:\n    return 'beta'\n",
        encoding="utf-8",
    )
    (root / "src" / "gamma.py").write_text(
        "def service_gamma() -> str:\n    return 'gamma'\n",
        encoding="utf-8",
    )
    handles = WorkspaceHandleStore()
    handles.add(WorkspaceHandle(WORKSPACE_ID, root, tmp_path))
    reference = WorkspaceRef(
        workspace_id=WORKSPACE_ID,
        base_commit="1" * 40,
        created_at=NOW,
    )
    index = LocalRepositoryIndex(
        index_root=tmp_path / "indexes",
        handles=handles,
        embedding_provider=Embeddings(),
        reranker=(
            reranker
            if reranker is not None
            else Reranker(fail=reranker_fails)
        ),
    )
    return index, reference


def test_search_repository_reranks_rrf_and_returns_traceable_ranges(
    tmp_path: Path,
) -> None:
    index, reference = make_index(tmp_path)

    evidence = asyncio.run(
        index.search_repository(
            reference,
            "service implementation",
            limit=3,
            timeout_seconds=1,
        )
    )

    assert evidence.degraded is False
    assert evidence.strategy == "hybrid+rerank"
    assert evidence.hits[0].path == "src/gamma.py"
    assert evidence.hits[0].rerank_score == 3.0
    assert evidence.hits[0].start_line >= 1
    assert evidence.hits[0].end_line >= evidence.hits[0].start_line
    assert evidence.index_id
    assert evidence.candidate_counts["rrf"] == 5


def test_reranker_failure_keeps_rrf_hits_and_marks_degraded(tmp_path: Path) -> None:
    index, reference = make_index(tmp_path, reranker_fails=True)

    evidence = asyncio.run(
        index.search_repository(
            reference,
            "service implementation",
            limit=3,
            timeout_seconds=1,
        )
    )

    assert evidence.degraded
    assert "rerank" in evidence.missing_channels
    assert evidence.strategy == "hybrid"
    assert evidence.hits
    assert all(hit.rerank_score is None for hit in evidence.hits)


def test_low_rerank_scores_return_no_result_instead_of_forged_hits(
    tmp_path: Path,
) -> None:
    index, reference = make_index(
        tmp_path,
        reranker=FixedScoreReranker((-4.0, -4.1, -4.2)),
    )

    evidence = asyncio.run(
        index.search_repository(
            reference,
            "unrelated quantum teleportation request",
            limit=3,
            timeout_seconds=1,
        )
    )

    assert evidence.no_result
    assert evidence.hits == ()
    assert evidence.strategy == "hybrid+rerank"


def test_conservative_threshold_keeps_negative_but_relevant_scores(
    tmp_path: Path,
) -> None:
    index, reference = make_index(
        tmp_path,
        reranker=FixedScoreReranker((-2.5, -3.1, -3.2)),
    )

    evidence = asyncio.run(
        index.search_repository(
            reference,
            "service implementation",
            limit=3,
            timeout_seconds=1,
        )
    )

    assert not evidence.no_result
    assert evidence.hits
    assert evidence.hits[0].rerank_score == -2.5
