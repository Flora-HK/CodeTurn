import pytest
from pydantic import ValidationError

from codeturn.domain.context import SemanticContextSummary


def test_semantic_summary_requires_valid_source_range() -> None:
    with pytest.raises(ValidationError):
        SemanticContextSummary(
            goal="Fix the parser",
            confirmed_decisions=(),
            constraints=(),
            open_questions=(),
            next_actions=(),
            source_event_range=(10, 3),
        )


def test_semantic_summary_round_trips_string_facts() -> None:
    summary = SemanticContextSummary(
        goal="Fix the parser",
        confirmed_decisions=("Keep the public API",),
        constraints=("Do not modify migrations",),
        open_questions=("Which fixture owns the failure?",),
        next_actions=("Inspect the failing assertion",),
        source_event_range=(1, 20),
    )
    assert summary.model_dump(mode="json")["source_event_range"] == [1, 20]
