from typing import Protocol, runtime_checkable

from codeturn.domain.context import ContextSummaryRequest, SemanticContextSummary


@runtime_checkable
class ContextSummarizer(Protocol):
    async def summarize(
        self,
        request: ContextSummaryRequest,
    ) -> SemanticContextSummary: ...
