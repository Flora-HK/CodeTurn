from typing import Protocol, runtime_checkable


@runtime_checkable
class EmbeddingProvider(Protocol):
    async def embed_documents(
        self,
        model: str,
        texts: tuple[str, ...],
        *,
        timeout_seconds: float,
        prefix: str = "",
    ) -> tuple[tuple[float, ...], ...]: ...

    async def embed_query(
        self,
        model: str,
        query: str,
        *,
        timeout_seconds: float,
    ) -> tuple[float, ...]: ...

    async def warmup(self, model: str, *, timeout_seconds: float) -> None: ...
