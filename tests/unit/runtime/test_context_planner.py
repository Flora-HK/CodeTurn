import pytest

from codeturn.domain.context_plan import ContextSelectionReason
from codeturn.runtime.context_planner import ContextPlanner, ContextUnit


def test_planner_keeps_required_units_and_omits_optional_over_budget() -> None:
    planner = ContextPlanner()
    units = (
        ContextUnit(sequence=1, priority=100, token_cost=30, required=True),
        ContextUnit(sequence=2, priority=90, token_cost=50),
        ContextUnit(sequence=3, priority=80, token_cost=30),
    )

    plan = planner.plan(units, base_tokens=10, token_budget=70)

    assert [item.sequence for item in plan.selected] == [1, 3]
    assert plan.selected[0].reason is ContextSelectionReason.PROTECTED
    assert plan.omitted[0].sequence == 2
    assert plan.estimated_tokens == 70


def test_planner_fails_when_required_units_cannot_fit() -> None:
    planner = ContextPlanner()
    units = (ContextUnit(sequence=1, priority=100, token_cost=80, required=True),)

    with pytest.raises(ValueError, match="required context exceeds budget"):
        planner.plan(units, base_tokens=30, token_budget=100)


def test_planner_uses_sequence_for_same_priority_ties() -> None:
    planner = ContextPlanner()
    units = (
        ContextUnit(sequence=2, priority=50, token_cost=5),
        ContextUnit(sequence=1, priority=50, token_cost=5),
    )

    plan = planner.plan(units, base_tokens=0, token_budget=10)

    assert [item.sequence for item in plan.selected] == [1, 2]


def test_planner_enforces_message_limit_without_dropping_required_units() -> None:
    planner = ContextPlanner()
    units = (
        ContextUnit(
            sequence=1,
            priority=100,
            token_cost=1,
            message_count=2,
            required=True,
        ),
        ContextUnit(
            sequence=2,
            priority=90,
            token_cost=1,
            message_count=2,
        ),
    )

    plan = planner.plan(
        units,
        base_tokens=0,
        token_budget=10,
        base_messages=1,
        max_messages=3,
    )

    assert [item.sequence for item in plan.selected] == [1]
    assert plan.omitted[0].sequence == 2


def test_required_unit_wins_even_when_optional_has_higher_priority() -> None:
    planner = ContextPlanner()
    units = (
        ContextUnit(sequence=1, priority=1, token_cost=20, required=True),
        ContextUnit(sequence=2, priority=100, token_cost=20),
    )

    plan = planner.plan(units, base_tokens=0, token_budget=20)

    assert [item.sequence for item in plan.selected] == [1]
    assert plan.omitted[0].sequence == 2
