from datetime import UTC, datetime
from uuid import UUID

import pytest
from pydantic import ValidationError

from codeturn.domain.context import (
    ContextSummary,
    SemanticContextSummary,
    SemanticNote,
)
from codeturn.domain.context_ledger import (
    AnchorKind,
    StateAnchor,
)
from codeturn.domain.enums import TestStatus

NOW = datetime(2026, 12, 11, 12, tzinfo=UTC)


def anchor(kind: AnchorKind, text: str) -> StateAnchor:
    return StateAnchor(
        kind=kind,
        text=text,
        source_event_ids=(UUID(int=41_001),),
    )


def test_semantic_note_requires_valid_source_range() -> None:
    with pytest.raises(ValidationError):
        SemanticNote(text="Observed fact", source_event_range=(10, 3))


def test_semantic_summary_cannot_create_confirmed_decision() -> None:
    with pytest.raises(ValidationError):
        SemanticContextSummary(
            goal="Fix the parser",
            confirmed_decisions=("Keep the public API",),
            source_event_range=(1, 20),
        )


def test_semantic_note_range_must_be_inside_summary_range() -> None:
    with pytest.raises(ValidationError):
        SemanticContextSummary(
            goal="Fix the parser",
            semantic_notes=(
                SemanticNote(
                    text="Invented outside source",
                    source_event_range=(100, 100),
                ),
            ),
            source_event_range=(1, 20),
        )


def test_context_summary_v3_round_trips_anchors_and_notes() -> None:
    summary = ContextSummary(
        session_goal=anchor(AnchorKind.GOAL, "Fix the parser"),
        current_objective=anchor(AnchorKind.REQUEST, "Inspect the failure"),
        confirmed_decisions=(
            anchor(AnchorKind.DECISION, "Keep the public API"),
        ),
        constraints=(
            anchor(AnchorKind.CONSTRAINT, "Do not modify migrations"),
        ),
        repository_facts=(),
        modified_files=(),
        last_test_status=TestStatus.UNKNOWN,
        failed_attempts=(),
        open_gaps=(),
        next_actions=(),
        semantic_notes=(
            SemanticNote(
                text="The parser failure started in the latest test run.",
                source_event_range=(1, 20),
            ),
        ),
        covered_event_segments=((1, 20),),
        source_event_range=(1, 20),
        workspace_generation=0,
        manifest_hash="a" * 64,
        summary_artifact_id=UUID(int=91),
        created_at=NOW,
    )

    encoded = summary.model_dump(mode="json")
    restored = ContextSummary.model_validate(encoded)

    assert encoded["schema_version"] == "continuity-summary-v3"
    assert restored.constraints[0].source_event_ids
    assert restored.semantic_notes[0].source_event_range == (1, 20)


def test_continuity_render_budget_preserves_constraints_after_large_goal() -> None:
    summary = ContextSummary(
        session_goal=anchor(AnchorKind.GOAL, "x" * 2_000),
        current_objective=StateAnchor(
            kind=AnchorKind.REQUEST,
            text="Inspect failure",
            source_event_ids=(UUID(int=42_002),),
        ),
        confirmed_decisions=(
            anchor(AnchorKind.DECISION, "Keep the public API"),
        ),
        constraints=(
            anchor(AnchorKind.CONSTRAINT, "Do not modify migrations"),
        ),
        repository_facts=(),
        modified_files=(),
        last_test_status=TestStatus.FAILED,
        failed_attempts=(),
        open_gaps=("Parser fixture still fails",),
        next_actions=("Inspect the failing assertion",),
        semantic_notes=(),
        covered_event_segments=((1, 20),),
        source_event_range=(1, 20),
        workspace_generation=0,
        manifest_hash="a" * 64,
        created_at=NOW,
    )

    rendered = summary.render_for_context(max_chars=512)

    assert "Do not modify migrations" in rendered
    assert "Keep the public API" in rendered
    assert "Parser fixture still fails" in rendered
