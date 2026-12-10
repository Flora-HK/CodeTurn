from uuid import UUID

import pytest
from pydantic import ValidationError

from codeturn.domain.context import ContextSummary, SemanticContextSummary
from codeturn.domain.enums import TestStatus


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


def test_context_summary_v2_requires_manifest_metadata() -> None:
    summary = ContextSummary(
        goal="Fix the parser",
        confirmed_decisions=("Keep the public API",),
        constraints=("Do not modify migrations",),
        repository_facts=(),
        modified_files=(),
        last_test_status=TestStatus.UNKNOWN,
        failed_attempts=(),
        open_questions=(),
        next_actions=(),
        source_event_range=(1, 20),
        workspace_generation=0,
        manifest_hash="a" * 64,
        summary_artifact_id=UUID(int=91),
    )

    encoded = summary.model_dump(mode="json")
    assert encoded["schema_version"] == "context-summary-v2"
    assert encoded["workspace_generation"] == 0
    assert encoded["manifest_hash"] == "a" * 64
    assert ContextSummary.model_validate(encoded).schema_version == "context-summary-v2"
