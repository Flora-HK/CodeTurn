from sqlalchemy import UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB

from repairpilot.adapters.database import tables


def constraint_names(table_name: str) -> set[str]:
    names: set[str] = set()
    for constraint in tables.metadata.tables[table_name].constraints:
        if isinstance(constraint, UniqueConstraint) and constraint.name is not None:
            names.add(str(constraint.name))
    return names


def test_metadata_contains_expected_tables() -> None:
    assert {
        "agent_runs",
        "agent_events",
        "agent_checkpoints",
        "agent_artifacts",
    } <= set(tables.metadata.tables)


def test_event_sequence_has_unique_constraint() -> None:
    assert "uq_agent_events_run_sequence" in constraint_names("agent_events")


def test_checkpoint_version_has_unique_constraint() -> None:
    assert "uq_agent_checkpoints_run_version" in constraint_names("agent_checkpoints")


def test_composite_state_columns_use_jsonb() -> None:
    runs = tables.metadata.tables["agent_runs"]
    events = tables.metadata.tables["agent_events"]
    checkpoints = tables.metadata.tables["agent_checkpoints"]

    assert isinstance(runs.c.spec.type, JSONB)
    assert isinstance(events.c.payload.type, JSONB)
    assert isinstance(checkpoints.c.workspace_ref.type, JSONB)
