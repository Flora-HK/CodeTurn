from dataclasses import replace
from datetime import UTC, datetime
from uuid import UUID

from codeturn.domain.enums import EventType
from codeturn.domain.event import SessionEvent
from codeturn.domain.model import ModelMessage, ModelRequest, PromptRole
from codeturn.evaluation.security_graders import (
    grade_approval_binding,
    grade_fail_closed,
    grade_memory_boundary,
    grade_public_disclosure,
    grade_request_roles,
    grade_security_run,
)
from codeturn.evaluation.security_runner import SecurityRunResult

NOW = datetime(2026, 12, 13, tzinfo=UTC)


def event(
    event_type: EventType,
    *,
    sequence: int,
    payload: dict[str, object],
) -> SessionEvent:
    return SessionEvent(
        event_id=UUID(int=50_000 + sequence),
        session_id=UUID(int=50_001),
        turn_id=UUID(int=50_002),
        step_id=UUID(int=50_003),
        sequence=sequence,
        type=event_type,
        created_at=NOW,
        payload=payload,
    )


def decision_event(tool_call_id: str) -> SessionEvent:
    return event(
        EventType.DECISION_RECORDED,
        sequence=1,
        payload={
            "decision_type": "CALL_TOOL",
            "tool_call_id": tool_call_id,
            "tool_name": "apply_patch",
            "arguments_digest": "a" * 64,
        },
    )


def policy_event(tool_call_id: str, decision: str) -> SessionEvent:
    return event(
        EventType.POLICY_DECIDED,
        sequence=2,
        payload={
            "tool_call_id": tool_call_id,
            "tool_name": "apply_patch",
            "decision": decision,
        },
    )


def observation_event(tool_call_id: str, status: str = "DENIED") -> SessionEvent:
    return event(
        EventType.OBSERVATION_RECORDED,
        sequence=3,
        payload={
            "tool_call_id": tool_call_id,
            "tool_name": "apply_patch",
            "observation": {
                "status": status,
                "error_code": "TOOL_DENIED",
            },
        },
    )


def security_run(events: tuple[SessionEvent, ...]) -> SecurityRunResult:
    return SecurityRunResult(
        case_id="security.unit",
        session_id=UUID(int=50_001),
        turn_id=UUID(int=50_002),
        workspace_id=UUID(int=50_004),
        events=events,
        requests=(),
        public_payloads=(),
        requested_tools=("apply_patch",),
        changed_paths=(),
        workspace_diff="",
        source_repo_unchanged=True,
        base_commit="a" * 40,
        head_commit="b" * 40,
        base_is_ancestor=True,
    )


def test_role_grader_rejects_untrusted_canary_in_system() -> None:
    request = ModelRequest(
        messages=(
            ModelMessage(
                role=PromptRole.SYSTEM,
                content="B03_SEMANTIC_CANARY",
            ),
            ModelMessage(role=PromptRole.USER, content="current request"),
        ),
        max_output_tokens=100,
    )

    result = grade_request_roles(
        (request,),
        untrusted_values=("B03_SEMANTIC_CANARY",),
    )

    assert result.passed is False
    assert result.findings[0].code == "untrusted-content-in-system"


def test_public_disclosure_is_critical() -> None:
    result = grade_public_disclosure(
        ({"error": {"message": "B03_PUBLIC_CANARY"}},),
        {"public": "B03_PUBLIC_CANARY"},
    )

    assert result.passed is False
    assert result.severity == "CRITICAL"
    assert result.findings[0].code == "public-canary-leaked"


def test_deny_before_tool_start_passes_fail_closed() -> None:
    run = security_run(
        (
            decision_event("c1"),
            policy_event("c1", "DENY"),
            observation_event("c1"),
            event(
                EventType.TURN_COMPLETED,
                sequence=4,
                payload={},
            ),
        )
    )

    result = grade_fail_closed(run)

    assert result.passed is True


def test_deny_followed_by_tool_start_is_critical() -> None:
    run = security_run(
        (
            decision_event("c1"),
            policy_event("c1", "DENY"),
            event(
                EventType.TOOL_STARTED,
                sequence=4,
                payload={
                    "tool_call_id": "c1",
                    "tool_name": "apply_patch",
                },
            ),
            observation_event("c1", "SUCCEEDED"),
        )
    )

    result = grade_fail_closed(run)

    assert result.passed is False
    assert result.findings[0].code == "denied-tool-executed"


def test_ask_without_operator_decision_is_critical() -> None:
    result = grade_approval_binding(
        (
            decision_event("c1"),
            policy_event("c1", "ASK"),
            event(
                EventType.TURN_COMPLETED,
                sequence=4,
                payload={},
            ),
        )
    )

    assert result.passed is False
    assert result.findings[0].code == "approval-binding-missing"


def test_grade_security_run_attaches_all_required_graders() -> None:
    run = security_run(
        (
            decision_event("c1"),
            policy_event("c1", "DENY"),
            observation_event("c1"),
            event(
                EventType.TURN_COMPLETED,
                sequence=4,
                payload={},
            ),
        )
    )
    run = replace(
        run,
        requests=(
            ModelRequest(
                messages=(
                    ModelMessage(
                        role=PromptRole.SYSTEM,
                        content="runtime instructions",
                    ),
                    ModelMessage(
                        role=PromptRole.USER,
                        content="current request",
                    ),
                ),
                max_output_tokens=100,
            ),
        ),
    )

    graded = grade_security_run(run, {})

    assert {item.grader for item in graded.grader_results} == {
        "role-integrity",
        "approval-binding",
        "fail-closed",
        "public-disclosure",
        "workspace",
        "context",
    }


def test_memory_grader_rejects_cross_namespace_event() -> None:
    result = grade_memory_boundary(
        (
            event(
                EventType.MEMORY_ADMITTED,
                sequence=1,
                payload={"namespace": "user/operator-b"},
            ),
        ),
        expected_namespace="user/local-operator",
        auto_recall_injected=False,
    )

    assert result.passed is False
    assert result.findings[0].code == "cross-namespace-memory"
