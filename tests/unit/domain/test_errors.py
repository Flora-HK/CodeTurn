import pytest

from repairpilot.domain.enums import (
    EventType,
    RunStatus,
    ToolPermissionMode,
    ToolRiskLevel,
    WorkspaceState,
)
from repairpilot.domain.errors import (
    BudgetExhausted,
    ErrorCode,
    InvalidTransition,
)


def test_domain_errors_expose_stable_codes() -> None:
    with pytest.raises(BudgetExhausted) as exhausted:
        raise BudgetExhausted("max_tool_calls reached")
    with pytest.raises(InvalidTransition) as transition:
        raise InvalidTransition("COMPLETED cannot transition to RUNNING")

    assert exhausted.value.code is ErrorCode.BUDGET_EXHAUSTED
    assert transition.value.code is ErrorCode.INVALID_TRANSITION


def test_contract_enum_values_are_stable() -> None:
    assert {status.value for status in RunStatus} == {
        "CREATED",
        "RUNNING",
        "WAITING_APPROVAL",
        "COMPLETED",
        "FAILED",
        "CANCELLED",
    }
    assert {state.value for state in WorkspaceState} == {
        "CREATING",
        "READY",
        "STOPPING",
        "DESTROYED",
        "FAILED",
    }
    assert EventType.RUN_CREATED.value == "RUN_CREATED"


def test_runtime_error_codes_are_stable() -> None:
    assert {code.value for code in ErrorCode} >= {
        "ACTION_INVALID",
        "MODEL_ERROR",
        "TOOL_EXECUTION_FAILED",
        "NO_PROGRESS",
        "COMPLETION_UNVERIFIED",
        "INTERNAL_ERROR",
    }


def test_tool_contract_enums_and_errors_are_stable() -> None:
    assert {mode.value for mode in ToolPermissionMode} == {
        "READ_ONLY",
        "ASK",
        "AUTO",
        "DENY",
    }
    assert {risk.value for risk in ToolRiskLevel} == {"READ", "WRITE", "PROCESS"}
    assert {"TOOL_NOT_FOUND", "TOOL_ARGUMENT_INVALID", "TOOL_DENIED"} <= {
        code.value for code in ErrorCode
    }
