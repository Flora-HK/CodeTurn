import pytest

from codeturn.adapters.sandbox.policy import TestCommandPolicy, ToolDenied
from codeturn.domain.decision import CallToolDecision
from codeturn.domain.enums import PolicyDecision
from codeturn.domain.tooling import ToolExecutionScope
from codeturn.runtime.tools.registry import ToolRuntime


def scope() -> ToolExecutionScope:
    return ToolExecutionScope.model_construct(
        session_id=__import__("uuid").UUID(int=1),
        turn_id=__import__("uuid").UUID(int=2),
        tool_call_id=__import__("uuid").UUID(int=3),
    )


def test_unknown_tool_and_invalid_arguments_are_denied() -> None:
    runtime = ToolRuntime(handlers={})
    unknown = runtime.prepare(
        CallToolDecision(
            tool_name="not_registered",
            arguments={},
            reason="Try unknown tool",
        ),
        scope(),
    )
    invalid = runtime.prepare(
        CallToolDecision(
            tool_name="apply_patch",
            arguments={"unified_diff": ""},
            reason="Try invalid patch",
        ),
        scope(),
    )

    assert unknown.decision is PolicyDecision.DENY
    assert unknown.error_code.value == "TOOL_NOT_FOUND"
    assert invalid.decision is PolicyDecision.DENY
    assert invalid.error_code.value == "TOOL_ARGUMENT_INVALID"


def test_patch_and_tests_require_approval() -> None:
    runtime = ToolRuntime(handlers={})
    patch = runtime.prepare(
        CallToolDecision(
            tool_name="apply_patch",
            arguments={
                "unified_diff": (
                    "diff --git a/value.py b/value.py\n"
                    "--- a/value.py\n"
                    "+++ b/value.py\n"
                    "@@ -1 +1 @@\n"
                    "-VALUE = 1\n"
                    "+VALUE = 2\n"
                )
            },
            reason="Apply reviewed patch",
        ),
        scope(),
    )
    tests = runtime.prepare(
        CallToolDecision(
            tool_name="run_tests",
            arguments={"targets": ["tests/test_value.py"]},
            reason="Verify patch",
        ),
        scope(),
    )

    assert patch.decision is PolicyDecision.ASK
    assert tests.decision is PolicyDecision.ASK
def test_test_policy_rejects_untrusted_command_and_injected_target() -> None:
    policy = TestCommandPolicy()
    untrusted = scope().model_copy(update={"test_command": ("bash", "-lc", "pytest")})
    trusted = scope().model_copy(
        update={"test_command": ("python", "-m", "pytest", "-q")}
    )

    with pytest.raises(ToolDenied):
        policy.resolve(untrusted, ())
    with pytest.raises(ToolDenied):
        policy.resolve(trusted, ("tests/test_value.py -k other",))
