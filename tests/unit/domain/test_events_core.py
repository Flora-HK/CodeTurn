from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

import pytest
from pydantic import ValidationError

from repairpilot.domain.actions import FinishAction
from repairpilot.domain.budgets import RunBudget
from repairpilot.domain.events import (
    ActionParsedEvent,
    ActionParsedPayload,
    EmptyPayload,
    EventAdapter,
    RunCreatedEvent,
    RunCreatedPayload,
    RunStartedEvent,
)
from repairpilot.domain.run import RunSpec

NOW = datetime(2026, 11, 27, 12, tzinfo=UTC)
RUN_ID = UUID("00000000-0000-4000-8000-000000000020")


def test_run_created_event_round_trips() -> None:
    event = RunCreatedEvent(
        event_id=UUID("00000000-0000-4000-8000-000000000021"),
        run_id=RUN_ID,
        sequence=1,
        created_at=NOW,
        payload=RunCreatedPayload(
            spec=RunSpec(
                task="fix null check",
                repo_ref="fixture",
                test_command=("pytest", "-q"),
                provider_profile="mock",
            ),
            budget=RunBudget(
                max_steps=5,
                max_tool_calls=10,
                max_input_tokens=1000,
                max_output_tokens=500,
                max_cost_usd=Decimal("0.10"),
                max_wall_time_seconds=300,
                no_progress_limit=2,
            ),
        ),
    )
    parsed = EventAdapter.validate_json(event.model_dump_json())
    assert isinstance(parsed, RunCreatedEvent)
    assert parsed.sequence == 1


def test_action_parsed_event_embeds_action_union() -> None:
    event = ActionParsedEvent(
        event_id=UUID("00000000-0000-4000-8000-000000000022"),
        run_id=RUN_ID,
        sequence=2,
        created_at=NOW,
        payload=ActionParsedPayload(
            step=1,
            action=FinishAction(summary="all tests pass"),
        ),
    )
    assert event.payload.action.type == "FINISH"


def test_sequence_must_be_positive() -> None:
    with pytest.raises(ValidationError):
        RunStartedEvent(
            event_id=UUID("00000000-0000-4000-8000-000000000023"),
            run_id=RUN_ID,
            sequence=0,
            created_at=NOW,
            payload=EmptyPayload(),
        )
