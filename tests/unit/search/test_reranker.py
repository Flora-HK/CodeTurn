import asyncio
import time
from pathlib import Path

import pytest

from codeturn.adapters.search.reranker import FastEmbedReranker, RerankerUnavailable


class FakeRerankerModel:
    def __init__(self) -> None:
        self.calls: list[tuple[str, list[str]]] = []

    def rerank(self, query, documents, batch_size=64):
        values = list(documents)
        self.calls.append((query, values))
        return [float(index) for index, _value in enumerate(values)]


def test_fastembed_reranker_loads_once_and_returns_scores(tmp_path: Path) -> None:
    created: list[FakeRerankerModel] = []

    def factory(_model: str, _cache: Path) -> FakeRerankerModel:
        item = FakeRerankerModel()
        created.append(item)
        return item

    async def scenario() -> None:
        reranker = FastEmbedReranker(cache_dir=tmp_path, factory=factory)
        first = await reranker.rerank(
            "query",
            ("first", "second"),
            timeout_seconds=1,
        )
        second = await reranker.rerank(
            "query",
            ("third",),
            timeout_seconds=1,
        )

        assert first == ((0.0, 0), (1.0, 1))
        assert second == ((0.0, 0),)
        assert len(created) == 1
        assert len(created[0].calls) == 2

    asyncio.run(scenario())


def test_reranker_timeout_has_stable_error_code(tmp_path: Path) -> None:
    def slow_factory(_model: str, _cache: Path) -> FakeRerankerModel:
        time.sleep(0.1)
        return FakeRerankerModel()

    async def scenario() -> None:
        reranker = FastEmbedReranker(cache_dir=tmp_path, factory=slow_factory)
        with pytest.raises(RerankerUnavailable) as captured:
            await reranker.rerank("query", ("document",), timeout_seconds=0.01)
        assert captured.value.code.value == "RERANK_UNAVAILABLE"

    asyncio.run(scenario())
