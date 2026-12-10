from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from codeturn.domain.budgets import BudgetUsage, TurnBudget, budget_exhaustion
from codeturn.domain.enums import BudgetKind, EventType
from codeturn.domain.event import SessionEvent
from codeturn.domain.model import ProviderCapabilities
from codeturn.domain.progress import assess_no_progress

SESSION_ID = UUID(int=1)
TURN_ID = UUID(int=2)
BASE_TIME = datetime(2026, 12, 5, 10, tzinfo=UTC)


def test_budget_gate_reports_each_limit_independently() -> None:
    budget = TurnBudget(
        max_steps=2,
        max_tool_calls=2,
        max_cost_usd=Decimal("0.10"),
        max_wall_time_seconds=10,
    )

    assert (
        budget_exhaustion(
            budget,
            BudgetUsage(steps_completed=2),
            next_step_index=3,
            active_elapsed_seconds=0,
        )
        is BudgetKind.STEPS
    )
    assert (
        budget_exhaustion(
            budget,
            BudgetUsage(tool_calls_started=2),
            starting_tool_call=True,
            active_elapsed_seconds=0,
        )
        is BudgetKind.TOOL_CALLS
    )
    assert (
        budget_exhaustion(
            budget,
            BudgetUsage(cost_usd=Decimal("0.10")),
            active_elapsed_seconds=0,
        )
        is BudgetKind.COST_USD
    )
    assert (
        budget_exhaustion(
            budget,
            BudgetUsage(),
            active_elapsed_seconds=10,
        )
        is BudgetKind.WALL_TIME
    )


def test_turn_input_budget_is_cumulative_and_separate_from_context_window() -> None:
    budget = TurnBudget(max_total_input_tokens=250_000, max_output_tokens=16_000)
    capabilities = ProviderCapabilities(
        context_window_tokens=128_000,
        max_output_tokens=16_000,
        safety_margin_tokens=4_000,
    )

    assert capabilities.usable_context_tokens == 108_000
    assert budget.max_total_input_tokens == 250_000
    assert (
        budget_exhaustion(
            budget,
            BudgetUsage(input_tokens=107_999),
            active_elapsed_seconds=0,
        )
        is None
    )
    assert (
        budget_exhaustion(
            budget,
            BudgetUsage(input_tokens=250_000),
            active_elapsed_seconds=0,
        )
        is BudgetKind.INPUT_TOKENS
    )


def test_legacy_max_input_tokens_is_read_as_total_input_budget() -> None:
    budget = TurnBudget(max_input_tokens=96_000)

    assert budget.max_total_input_tokens == 96_000
    assert budget.max_input_tokens == 96_000


def event(
    sequence: int,
    event_type: EventType,
    *,
    payload: dict | None = None,
) -> SessionEvent:
    return SessionEvent(
        event_id=UUID(int=1000 + sequence),
        session_id=SESSION_ID,
        turn_id=TURN_ID,
        step_id=UUID(int=10 + sequence),
        sequence=sequence,
        type=event_type,
        created_at=BASE_TIME,
        payload=payload or {},
    )


def tool_observation(
    sequence: int,
    *,
    tool_call_id: UUID,
    tool_name: str,
    digest: str,
    risk: str,
    content: str,
    made_progress: bool,
) -> tuple[SessionEvent, ...]:
    payload = {
        "tool_call_id": str(tool_call_id),
        "tool_name": tool_name,
        "arguments_digest": digest,
        "tool_risk": risk,
    }
    return (
        event(
            sequence,
            EventType.POLICY_DECIDED,
            payload={**payload, "decision": "ALLOW"},
        ),
        event(sequence + 1, EventType.TOOL_STARTED, payload=payload),
        event(
            sequence + 2,
            EventType.OBSERVATION_RECORDED,
            payload={
                **payload,
                "observation": {
                    "status": "SUCCEEDED",
                    "summary": "summary is not part of the progress fingerprint",
                    "structured_data": {"content": content},
                    "artifact_refs": [],
                    "truncated": False,
                    "duration_ms": sequence,
                    "error_code": None,
                    "made_progress": made_progress,
                },
            },
        ),
    )


def test_repeated_identical_read_evidence_reaches_no_progress_limit() -> None:
    events = (
        *tool_observation(
            1,
            tool_call_id=UUID(int=20),
            tool_name="read_file",
            digest="a" * 64,
            risk="READ",
            content="same",
            made_progress=True,
        ),
        *tool_observation(
            4,
            tool_call_id=UUID(int=21),
            tool_name="read_file",
            digest="a" * 64,
            risk="READ",
            content="same",
            made_progress=True,
        ),
    )

    result = assess_no_progress(events, turn_id=TURN_ID, limit=2)

    assert result.reached_limit
    assert result.streak == 2


def test_write_progress_allows_the_same_read_again() -> None:
    events = (
        *tool_observation(
            1,
            tool_call_id=UUID(int=20),
            tool_name="read_file",
            digest="a" * 64,
            risk="READ",
            content="before",
            made_progress=True,
        ),
        *tool_observation(
            4,
            tool_call_id=UUID(int=21),
            tool_name="apply_patch",
            digest="b" * 64,
            risk="WRITE",
            content="changed",
            made_progress=True,
        ),
        *tool_observation(
            7,
            tool_call_id=UUID(int=22),
            tool_name="read_file",
            digest="a" * 64,
            risk="READ",
            content="after",
            made_progress=True,
        ),
    )

    result = assess_no_progress(events, turn_id=TURN_ID, limit=2)

    assert not result.reached_limit
    assert result.streak == 1


def test_changing_arguments_resets_no_progress_streak() -> None:
    events = (
        *tool_observation(
            1,
            tool_call_id=UUID(int=20),
            tool_name="read_file",
            digest="a" * 64,
            risk="READ",
            content="same",
            made_progress=True,
        ),
        *tool_observation(
            4,
            tool_call_id=UUID(int=21),
            tool_name="read_file",
            digest="b" * 64,
            risk="READ",
            content="same",
            made_progress=True,
        ),
    )

    result = assess_no_progress(events, turn_id=TURN_ID, limit=2)

    assert not result.reached_limit
    assert result.streak == 1
