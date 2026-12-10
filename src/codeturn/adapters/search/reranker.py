import asyncio
import threading
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any, Protocol

from fastembed.rerank.cross_encoder import TextCrossEncoder  # pyright: ignore[reportMissingTypeStubs]

from codeturn.domain.errors import RerankerUnavailable

DEFAULT_RERANKER_MODEL = "BAAI/bge-reranker-base"


class _RerankerModel(Protocol):
    def rerank(
        self,
        query: str,
        documents: Iterable[str],
        batch_size: int = 64,
    ) -> Iterable[Any]: ...


class FastEmbedReranker:
    def __init__(
        self,
        *,
        cache_dir: Path,
        model: str = DEFAULT_RERANKER_MODEL,
        batch_size: int = 16,
        factory: Callable[[str, Path], _RerankerModel] | None = None,
    ) -> None:
        self._cache_dir = cache_dir
        self._model_name = model
        self._batch_size = batch_size
        self._factory = factory or _fastembed_factory
        self._model: _RerankerModel | None = None
        self._lock = threading.Lock()

    async def rerank(
        self,
        query: str,
        documents: tuple[str, ...],
        *,
        timeout_seconds: float,
    ) -> tuple[tuple[float, int], ...]:
        if not documents:
            return ()
        try:
            async with asyncio.timeout(timeout_seconds):
                model = await asyncio.to_thread(self._load)
                scores = await asyncio.to_thread(
                    self._inference,
                    model,
                    query,
                    documents,
                )
        except TimeoutError as exc:
            raise RerankerUnavailable("reranker timed out") from exc
        except RerankerUnavailable:
            raise
        except Exception as exc:
            raise RerankerUnavailable("reranker failed") from exc
        if len(scores) != len(documents):
            raise RerankerUnavailable("reranker result count mismatch")
        return tuple(
            (float(score), index)
            for index, score in enumerate(scores)
        )

    def _load(self) -> _RerankerModel:
        with self._lock:
            if self._model is None:
                self._cache_dir.mkdir(parents=True, exist_ok=True)
                self._model = self._factory(self._model_name, self._cache_dir)
            return self._model

    def _inference(
        self,
        model: _RerankerModel,
        query: str,
        documents: tuple[str, ...],
    ) -> list[float]:
        return [
            float(score)
            for score in model.rerank(query, documents, self._batch_size)
        ]


def _fastembed_factory(model: str, cache_dir: Path) -> TextCrossEncoder:
    return TextCrossEncoder(
        model_name=model,
        cache_dir=str(cache_dir),
        lazy_load=False,
    )
