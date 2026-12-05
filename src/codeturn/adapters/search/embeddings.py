import asyncio
import threading
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any, Protocol

from fastembed import TextEmbedding

from codeturn.domain.errors import EmbeddingUnavailable


class _EmbeddingModel(Protocol):
    def embed(
        self,
        documents: list[str],
        batch_size: int = 256,
    ) -> Iterable[Any]: ...


class FastEmbedModelManager:
    def __init__(
        self,
        *,
        cache_dir: Path,
        factory: Callable[[str, Path], _EmbeddingModel] | None = None,
    ) -> None:
        self._cache_dir = cache_dir
        self._factory = factory or _fastembed_factory
        self._models: dict[str, _EmbeddingModel] = {}
        self._locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()

    async def load(self, model: str, *, timeout_seconds: float) -> _EmbeddingModel:
        existing = self._models.get(model)
        if existing is not None:
            return existing
        lock = self._model_lock(model)
        try:
            async with asyncio.timeout(timeout_seconds):
                return await asyncio.to_thread(self._load_locked, model, lock)
        except TimeoutError as exc:
            raise EmbeddingUnavailable("embedding model load timed out") from exc
        except EmbeddingUnavailable:
            raise
        except Exception as exc:
            raise EmbeddingUnavailable("embedding model load failed") from exc

    def _load_locked(self, model: str, lock: threading.Lock) -> _EmbeddingModel:
        with lock:
            existing = self._models.get(model)
            if existing is not None:
                return existing
            self._cache_dir.mkdir(parents=True, exist_ok=True)
            loaded = self._factory(model, self._cache_dir)
            self._models[model] = loaded
            return loaded

    def _model_lock(self, model: str) -> threading.Lock:
        with self._guard:
            return self._locks.setdefault(model, threading.Lock())


class FastEmbedEmbeddingProvider:
    def __init__(
        self,
        models: FastEmbedModelManager,
        *,
        batch_size: int = 32,
    ) -> None:
        self._models = models
        self._batch_size = batch_size

    async def embed_documents(
        self,
        model: str,
        texts: tuple[str, ...],
        *,
        timeout_seconds: float,
        prefix: str = "",
    ) -> tuple[tuple[float, ...], ...]:
        loaded = await self._models.load(model, timeout_seconds=timeout_seconds)
        vectors: list[tuple[float, ...]] = []
        try:
            async with asyncio.timeout(timeout_seconds):
                for index in range(0, len(texts), self._batch_size):
                    batch = [
                        f"{prefix}{document}"
                        for document in texts[index : index + self._batch_size]
                    ]
                    result = await asyncio.to_thread(
                        _embed_batch,
                        loaded,
                        batch,
                        self._batch_size,
                    )
                    vectors.extend(result)
        except TimeoutError as exc:
            raise EmbeddingUnavailable("embedding inference timed out") from exc
        except Exception as exc:
            raise EmbeddingUnavailable("embedding inference failed") from exc
        return tuple(vectors)

    async def embed_query(
        self,
        model: str,
        query: str,
        *,
        timeout_seconds: float,
    ) -> tuple[float, ...]:
        vectors = await self.embed_documents(
            model,
            (query,),
            timeout_seconds=timeout_seconds,
            prefix="query: " if "multilingual-e5" in model else "",
        )
        return vectors[0]

    async def warmup(self, model: str, *, timeout_seconds: float) -> None:
        await self.embed_query(model, "warmup", timeout_seconds=timeout_seconds)


def _fastembed_factory(model: str, cache_dir: Path) -> TextEmbedding:
    return TextEmbedding(
        model_name=model,
        cache_dir=str(cache_dir),
        lazy_load=False,
    )


def _embed_batch(
    model: _EmbeddingModel,
    batch: list[str],
    batch_size: int,
) -> list[tuple[float, ...]]:
    return [
        tuple(float(value) for value in vector)
        for vector in model.embed(batch, batch_size)
    ]
