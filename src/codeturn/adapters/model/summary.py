from codeturn.domain.context import (
    ContextSummaryRequest,
    SemanticContextSummary,
    SemanticNote,
)


class DeterministicContextSummarizer:
    async def summarize(
        self,
        request: ContextSummaryRequest,
    ) -> SemanticContextSummary:
        notes = tuple(
            SemanticNote(
                text=message.content[:1000],
                source_event_range=(message.sequence, message.sequence),
            )
            for message in request.user_messages
            if any(
                marker in message.content.casefold()
                for marker in ("must ", "must not", "do not", "不要", "必须", "禁止")
            )
        )
        return SemanticContextSummary(
            goal=request.goal_hint[:8000] or "Continue the session",
            lookup_hints=(
                ("Analyze the latest test failure",)
                if request.facts.last_test_status.value == "FAILED"
                else ()
            ),
            semantic_notes=notes[-20:],
            source_event_range=request.source_event_range,
        )
