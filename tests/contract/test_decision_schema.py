import pytest
from pydantic import ValidationError

from codeturn.domain.decision import CallToolDecision, RespondDecision, parse_decision


def test_respond_decision_round_trip() -> None:
    decision = parse_decision(
        '{"type":"RESPOND","schema_version":"codeturn-v1",'
        '"content":"The repository has a clean runtime boundary."}'
    )
    assert isinstance(decision, RespondDecision)
    assert decision.content.startswith("The repository")


def test_call_tool_decision_has_strict_arguments() -> None:
    decision = parse_decision(
        '{"type":"CALL_TOOL","schema_version":"codeturn-v1",'
        '"tool_name":"read_file","arguments":{"path":"src/app.py"},'
        '"reason":"Inspect application wiring"}'
    )
    assert isinstance(decision, CallToolDecision)
    assert decision.arguments == {"path": "src/app.py"}


def test_decision_rejects_unknown_type_and_free_text() -> None:
    with pytest.raises(ValidationError):
        parse_decision(
            '{"type":"FINISH","schema_version":"codeturn-v1","summary":"done"}'
        )
    with pytest.raises(ValidationError):
        parse_decision("I finished the task.")
