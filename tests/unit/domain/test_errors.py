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
    SandboxUnavailable,
    ToolTimeout,
    WorkspaceUnavailable,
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


def test_workspace_and_sandbox_errors_have_stable_codes() -> None:
    with pytest.raises(WorkspaceUnavailable) as workspace:
        raise WorkspaceUnavailable("workspace unavailable")
    with pytest.raises(SandboxUnavailable) as sandbox:
        raise SandboxUnavailable("sandbox unavailable")
    with pytest.raises(ToolTimeout) as timeout:
        raise ToolTimeout("tool timed out")

    assert workspace.value.code is ErrorCode.WORKSPACE_UNAVAILABLE
    assert sandbox.value.code is ErrorCode.SANDBOX_UNAVAILABLE
    assert timeout.value.code is ErrorCode.TOOL_TIMEOUT


def test_context_compaction_error_has_stable_code() -> None:
    assert ErrorCode.CONTEXT_COMPACTION_FAILED.value == "CONTEXT_COMPACTION_FAILED"


def test_persistence_error_codes_are_stable() -> None:
    assert {
        ErrorCode.RUN_VERSION_CONFLICT.value,
        ErrorCode.RUN_LEASE_CONFLICT.value,
        ErrorCode.RUN_NOT_RESUMABLE.value,
        ErrorCode.DATABASE_UNAVAILABLE.value,
    } == {
        "RUN_VERSION_CONFLICT",
        "RUN_LEASE_CONFLICT",
        "RUN_NOT_RESUMABLE",
        "DATABASE_UNAVAILABLE",
    }
