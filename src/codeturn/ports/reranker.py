from typing import Protocol, runtime_checkable


@runtime_checkable
class RerankerProvider(Protocol):
    async def rerank(
        self,
        query: str,
        documents: tuple[str, ...],
        *,
        timeout_seconds: float,
    ) -> tuple[tuple[float, int], ...]: ...
