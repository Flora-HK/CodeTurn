import asyncio
import time
from pathlib import Path

import pytest

from codeturn.adapters.search.embeddings import (
    EmbeddingUnavailable,
    FastEmbedEmbeddingProvider,
    FastEmbedModelManager,
)


class FakeEmbeddingModel:
    def __init__(self) -> None:
        self.batches: list[list[str]] = []
        self.total = 0

    def embed(self, texts, batch_size=32):
        values = list(texts)
        self.batches.extend(
            values[index : index + batch_size]
            for index in range(0, len(values), batch_size)
        )
        start = self.total
        self.total += len(values)
        return ([float(start + index), 1.0] for index, _value in enumerate(values))


class SlowEmbeddingModel:
    def embed(self, texts, batch_size=32):
        _ = texts, batch_size
        time.sleep(0.1)
        return ([1.0, 0.0] for _ in range(1))


def test_model_manager_loads_each_model_once_and_provider_batches(
    tmp_path: Path,
) -> None:
    created: list[FakeEmbeddingModel] = []

    def factory(_model: str, _cache: Path) -> FakeEmbeddingModel:
        model = FakeEmbeddingModel()
        created.append(model)
        return model

    async def scenario() -> None:
        manager = FastEmbedModelManager(cache_dir=tmp_path, factory=factory)
        provider = FastEmbedEmbeddingProvider(manager, batch_size=2)
        first = await manager.load("model-a", timeout_seconds=1)
        second = await manager.load("model-a", timeout_seconds=1)
        vectors = await provider.embed_documents(
            "model-a",
            ("one", "two", "three"),
            timeout_seconds=1,
        )

        assert first is second
        assert len(created) == 1
        assert len(created[0].batches) == 2
        assert vectors == ((0.0, 1.0), (1.0, 1.0), (2.0, 1.0))

    asyncio.run(scenario())


def test_model_load_timeout_has_stable_error_code(tmp_path: Path) -> None:
    async def scenario() -> None:
        manager = FastEmbedModelManager(
            cache_dir=tmp_path,
            factory=lambda _model, _cache: _slow_factory()
        )
        with pytest.raises(EmbeddingUnavailable) as captured:
            await manager.load("slow-model", timeout_seconds=0.01)
        assert captured.value.code.value == "EMBEDDING_UNAVAILABLE"

    asyncio.run(scenario())


def _slow_factory() -> SlowEmbeddingModel:
    time.sleep(0.1)
    return SlowEmbeddingModel()
