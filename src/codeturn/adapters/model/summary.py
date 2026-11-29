from codeturn.domain.context import ContextSummaryRequest, SemanticContextSummary


class DeterministicContextSummarizer:
    async def summarize(
        self,
        request: ContextSummaryRequest,
    ) -> SemanticContextSummary:
        constraints = tuple(
            message[:1000]
            for message in request.messages[-20:]
            if any(
                marker in message.casefold()
                for marker in ("must ", "must not", "do not", "不要", "必须", "禁止")
            )
        )
        open_questions = tuple(
            message[:1000]
            for message in request.messages[-20:]
            if message.rstrip().endswith(("?", "？"))
        )
        next_actions = ()
        if request.facts.last_test_status.value == "FAILED":
            next_actions = ("Analyze the latest test failure",)
        elif request.facts.modified_files:
            next_actions = ("Run tests for the modified files",)
        return SemanticContextSummary(
            goal=request.goal_hint[:8000] or "Continue the session",
            confirmed_decisions=(),
            constraints=constraints[-20:],
            open_questions=open_questions[-20:],
            next_actions=next_actions,
            source_event_range=request.source_event_range,
        )
