from typing import Any
from uuid import UUID

import pytest

from repairpilot.domain.enums import ToolCallStatus
from repairpilot.domain.tooling import Observation
from repairpilot.runtime.context_models import ContextToolRecord
from repairpilot.runtime.context_policy import (
    ContextCompactionConfig,
    ContextCompactionPolicy,
)
from tests.support.factories import make_run


def record(index: int, *, summary: str | None = None) -> ContextToolRecord:
    return ContextToolRecord(
        tool_call_id=UUID(int=index + 800),
        tool_name="read_file",
        arguments_digest=f"{index:064x}",
        observation=Observation(
            status=ToolCallStatus.SUCCEEDED,
            summary=summary or f"observation {index}",
        ),
    )


def test_no_compaction_below_all_thresholds() -> None:
    decision = ContextCompactionPolicy().decide(
        make_run(),
        tuple(record(index) for index in range(7)),
        estimated_input_tokens=10,
        remaining_input_tokens=100,
    )

    assert decision.should_compact is False
    assert decision.reason is None
    assert decision.compactible_record_count == 1


def test_input_budget_ratio_triggers_compaction() -> None:
    decision = ContextCompactionPolicy().decide(
        make_run(),
        tuple(record(index) for index in range(8)),
        estimated_input_tokens=80,
        remaining_input_tokens=100,
    )

    assert decision.should_compact is True
    assert decision.reason in {"input_budget", "record_limit"}


def test_observation_budget_ratio_triggers_compaction() -> None:
    policy = ContextCompactionPolicy(
        ContextCompactionConfig(
            trigger_ratio=1.0,
            observation_ratio=0.1,
            keep_recent_records=6,
            min_compactible_records=1,
        )
    )
    decision = policy.decide(
        make_run(),
        tuple(record(index, summary="x" * 200) for index in range(8)),
        estimated_input_tokens=1,
        remaining_input_tokens=100,
    )

    assert decision.should_compact is True
    assert decision.reason == "observation_budget"


def test_three_identical_observations_trigger_compaction() -> None:
    records = tuple(record(index) for index in range(4)) + tuple(
        record(index, summary="same") for index in range(4, 7)
    )
    policy = ContextCompactionPolicy(
        ContextCompactionConfig(
            trigger_ratio=1.0,
            observation_ratio=1.0,
            keep_recent_records=6,
            min_compactible_records=1,
        )
    )
    decision = policy.decide(
        make_run(),
        records,
        estimated_input_tokens=1,
        remaining_input_tokens=10_000,
    )

    assert decision.should_compact is True
    assert decision.reason == "duplicate_logs"


def test_record_limit_triggers_only_when_old_records_exist() -> None:
    policy = ContextCompactionPolicy(
        ContextCompactionConfig(
            trigger_ratio=1.0,
            observation_ratio=1.0,
            keep_recent_records=6,
            min_compactible_records=2,
        )
    )
    below = policy.decide(
        make_run(),
        tuple(record(index) for index in range(7)),
        estimated_input_tokens=1,
        remaining_input_tokens=10_000,
    )
    reached = policy.decide(
        make_run(),
        tuple(record(index) for index in range(8)),
        estimated_input_tokens=1,
        remaining_input_tokens=10_000,
    )

    assert below.should_compact is False
    assert reached.should_compact is True
    assert reached.reason == "record_limit"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"trigger_ratio": 0},
        {"trigger_ratio": 1.1},
        {"observation_ratio": 0},
        {"keep_recent_records": 0},
        {"min_compactible_records": 0},
        {"duplicate_streak_limit": 1},
        {"max_summary_chars": 0},
    ],
)
def test_invalid_config_is_rejected(kwargs: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        ContextCompactionConfig(**kwargs)
